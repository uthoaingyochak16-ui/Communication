"""Frontend container server (FastAPI): serves the built React app and forwards
/api, /api/ws (WebSocket) and /uploads to the backend container.

Visitors only ever talk to this server, so it also decides who the visitor is
(X-Forwarded-For), adds the browser security headers, caps upload size and
rate-limits the login / public registration endpoints before they reach the API.
"""
from __future__ import annotations

import asyncio
import ipaddress
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.background import BackgroundTask
from starlette.middleware.gzip import GZipMiddleware
from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import ConnectionClosed

def _host_of(url: str) -> str:
    return re.sub(r"^https?://", "", (url or "").strip()).split("/")[0].split(":")[0].lower()


# Two addresses (both optional; with only one domain everything is served everywhere as before):
#   PUBLIC_LINK_BASE_URL  the domain of program / registration links. Only the public pages and the public API
#                         answer there; the control panel, login and every staff API are "not found".
#   ADMIN_BASE_URL        the control panel's own (sub)domain.
PUBLIC_LINK_BASE_URL = os.environ.get("PUBLIC_LINK_BASE_URL", "").strip().rstrip("/")
PUBLIC_HOST = _host_of(PUBLIC_LINK_BASE_URL)
ADMIN_HOST = _host_of(os.environ.get("ADMIN_BASE_URL", ""))
SPLIT_DOMAINS = bool(PUBLIC_HOST and ADMIN_HOST and PUBLIC_HOST != ADMIN_HOST)
# what the public domain serves: the registration pages of the React app, their API and files, and Meta's webhook
PUBLIC_PAGES = re.compile(r"^/(?:$|register(?:/success|/error)?/?$|verify/[^/]+/?$|s/[^/]+/?$)")
PUBLIC_PREFIXES = ("/api/public/", "/api/webhooks/", "/uploads/", "/assets/", "/legal/")

BACKEND_URL = os.environ.get("BACKEND_URL", "http://backend:8000").rstrip("/")
BACKEND_WS_URL = re.sub(r"^http", "ws", BACKEND_URL)
# our own Asterisk PBX's SIP WebSocket on the internal network (docker-compose: asterisk:8088)
PBX_WS_URL = os.environ.get("PBX_WS_URL", "ws://asterisk:8088/ws")
DIST_DIR = Path(os.environ.get("DIST_DIR", Path(__file__).resolve().parent.parent / "dist")).resolve()
# above the largest backend upload limit (chat files: 30 MB) + multipart overhead,
# so the backend, not this proxy, answers oversize uploads with its own message
MAX_BODY_BYTES = int(os.environ.get("MAX_BODY_MB", "32")) * 1024 * 1024
# call recordings may be 100 MB (their own limit in the backend): only these two addresses take that much
RECORDING_UPLOAD = re.compile(r"^/api/(calls/records/upload|call-logs/records/\d+/audio)$")
MAX_RECORDING_BYTES = 101 * 1024 * 1024
PROXY_TIMEOUT_SECONDS = 75

# The real visitor IP. Only a proxy on this machine / private network (the
# host's TLS proxy, cloudflared, a load balancer) may tell us who the visitor
# is; anything a visitor writes into X-Forwarded-For themselves is ignored.
# Behind another public proxy add its ranges in TRUSTED_PROXY_CIDRS (comma separated).
TRUSTED_PROXIES = [
    ipaddress.ip_network(cidr.strip())
    for cidr in ("127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,::1/128,fc00::/7,"
                 + os.environ.get("TRUSTED_PROXY_CIDRS", "")).split(",")
    if cidr.strip()
]

# one policy for the web app
APP_CSP = (
    "default-src 'self'; script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net; "
    "font-src 'self' data: https://fonts.gstatic.com https://cdn.jsdelivr.net; "
    "img-src 'self' data: blob: https:; media-src 'self' data: blob: https:; connect-src 'self' wss: https:; "
    "frame-src https:; object-src 'none'; base-uri 'self'; form-action 'self' https:; frame-ancestors 'self'"
)
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "SAMEORIGIN",
    # the in-browser SIP softphone needs this site's own microphone and the
    # caller's voice must play (autoplay); other sites / frames still get neither
    "Permissions-Policy": "accelerometer=(), autoplay=(self), camera=(), geolocation=(), gyroscope=(), "
                          "magnetometer=(), microphone=(self), payment=(), usb=()",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    # browsers honour HSTS only over HTTPS, so this is harmless on plain http
    "Strict-Transport-Security": "max-age=31536000",
}
UPLOAD_HEADERS = {
    # the backend also sends these; repeated so a cache/CDN copy keeps them
    "Cache-Control": "public, max-age=604800",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; img-src 'self'; media-src 'self'; sandbox",
}

# hop-by-hop headers belong to one connection and are never forwarded
HOP_BY_HOP = {
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
    "trailers", "transfer-encoding", "upgrade", "host", "content-length",
    "x-forwarded-for", "x-forwarded-proto", "x-forwarded-host", "x-real-ip", "forwarded",
}
# only a real file is cached by the browser / Cloudflare (UPLOAD_HEADERS' week); anything else is no-store
CACHEABLE_STATUS = {200, 206, 304}
RESPONSE_SKIP = {"connection", "keep-alive", "transfer-encoding", "upgrade", "trailer", "proxy-authenticate"}


class RateLimit:
    """Token bucket per visitor IP: `per_minute` steady rate plus a `burst` allowance."""

    def __init__(self, per_minute: float, burst: int) -> None:
        self.rate = per_minute / 60
        self.capacity = burst + 1
        self.buckets: dict[str, tuple[float, float]] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        if len(self.buckets) > 50_000:  # drop visitors whose bucket has refilled anyway
            self.buckets = {k: v for k, v in self.buckets.items()
                            if v[0] + (now - v[1]) * self.rate < self.capacity}
        tokens, last = self.buckets.get(key, (self.capacity, now))
        tokens = min(self.capacity, tokens + (now - last) * self.rate)
        allowed = tokens >= 1
        self.buckets[key] = (tokens - 1 if allowed else tokens, now)
        return allowed


# login / register / reset: 10 requests a minute per visitor, before the API
RATE_LIMITS = (
    (re.compile(r"^/api/auth/(login|register|forgot-password|reset-password)$"), RateLimit(10, 10)),
    (re.compile(r"^/api/public/registrations/"), RateLimit(30, 20)),
)


def _is_trusted(ip: str) -> bool:
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(address in network for network in TRUSTED_PROXIES)


def visitor_ip(peer: str | None, forwarded_for: str) -> str:
    """Walk X-Forwarded-For from the right while the hops are trusted proxies."""
    ip = peer or "0.0.0.0"
    if not _is_trusted(ip):
        return ip
    for hop in reversed([h.strip() for h in forwarded_for.split(",") if h.strip()]):
        try:
            ipaddress.ip_address(hop)
        except ValueError:
            break  # not an address: keep the last trustworthy hop
        ip = hop
        if not _is_trusted(hop):
            break
    return ip


def forwarded_headers(conn: Request | WebSocket) -> dict[str, str]:
    peer = conn.client.host if conn.client else None
    ip = visitor_ip(peer, conn.headers.get("x-forwarded-for", ""))
    proto = conn.headers.get("x-forwarded-proto", "") if peer and _is_trusted(peer) else ""
    if proto not in ("http", "https"):
        proto = "https" if conn.url.scheme in ("https", "wss") else "http"
    return {"X-Real-IP": ip, "X-Forwarded-For": ip, "X-Forwarded-Proto": proto}


backend = httpx.AsyncClient(
    base_url=BACKEND_URL,
    timeout=httpx.Timeout(PROXY_TIMEOUT_SECONDS, connect=10),
    # keep connections to the API open (no new TCP handshake per request)
    limits=httpx.Limits(max_connections=200, max_keepalive_connections=32),
    follow_redirects=False,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    await backend.aclose()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.api_route("/healthz", methods=["GET", "HEAD"], include_in_schema=False)
def healthz():
    return PlainTextResponse("ok\n")


class _BodyTooLarge(Exception):
    pass


async def _limited_body(request: Request, limit: int):
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > limit:
            raise _BodyTooLarge
        yield chunk


async def _proxy(request: Request, extra_headers: dict[str, str] | None = None) -> Response:
    path = request.url.path
    for pattern, limit in RATE_LIMITS:
        if pattern.match(path):
            ip = forwarded_headers(request)["X-Real-IP"]
            if not limit.allow(ip):
                return JSONResponse({"detail": "Too many requests, please try again later"}, status_code=429)
            break

    max_body = max(MAX_BODY_BYTES, MAX_RECORDING_BYTES) if RECORDING_UPLOAD.match(path) else MAX_BODY_BYTES
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > max_body:
        return JSONResponse({"detail": "Request body too large"}, status_code=413)

    headers = [(k, v) for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP]
    # keep the visitor's Host: the backend checks it against ALLOWED_HOSTS and builds links from it
    headers.append(("Host", request.headers.get("host", "")))
    headers.extend(forwarded_headers(request).items())

    has_body = request.method not in ("GET", "HEAD", "OPTIONS")
    # forward the path exactly as the browser sent it (still percent-encoded)
    target = request.scope.get("raw_path", path.encode()).decode("latin-1")
    if request.url.query:
        target += f"?{request.url.query}"
    upstream_request = backend.build_request(
        request.method,
        target,
        headers=headers,
        content=_limited_body(request, max_body) if has_body else None,
    )
    try:
        upstream = await backend.send(upstream_request, stream=True)
    except _BodyTooLarge:
        return JSONResponse({"detail": "Request body too large"}, status_code=413)
    except httpx.TimeoutException:
        return JSONResponse({"detail": "Backend timed out"}, status_code=504)
    except httpx.TransportError:
        return JSONResponse({"detail": "Backend unavailable"}, status_code=502)

    response = StreamingResponse(
        upstream.aiter_raw(),  # raw: the backend's gzip is passed through untouched
        status_code=upstream.status_code,
        background=BackgroundTask(upstream.aclose),
    )
    raw = [(k.lower().encode("latin-1"), v.encode("latin-1"))
           for k, v in upstream.headers.multi_items() if k.lower() not in RESPONSE_SKIP]
    if extra_headers and upstream.status_code not in CACHEABLE_STATUS:
        # an error (404 / 400 / 5xx during a deploy …) must never be kept: with the week-long cache a picture
        # that failed once stayed "gone" for 7 days (user, 14 Dec 2026: profile / group / guest pictures vanished)
        extra_headers = {**extra_headers, "Cache-Control": "no-store"}
    if extra_headers:
        override = {k.lower() for k in extra_headers}
        raw = [h for h in raw if h[0].decode("latin-1") not in override]
        raw += [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in extra_headers.items()]
    response.raw_headers = raw  # keeps repeated headers such as Set-Cookie
    return response


@app.api_route("/api/{rest:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
               include_in_schema=False)
async def proxy_api(request: Request):
    return await _proxy(request)


@app.api_route("/uploads/{rest:path}", methods=["GET", "HEAD"], include_in_schema=False)
async def proxy_uploads(request: Request):
    return await _proxy(request, UPLOAD_HEADERS)


@app.websocket("/api/ws/call-live")  # the live words of a call (backend call_live_text.py)
@app.websocket("/api/ws")
async def proxy_websocket(websocket: WebSocket):
    # WebSocket authentication uses a query-string token: it is never logged here
    # (uvicorn runs with --no-access-log).
    url = f"{BACKEND_WS_URL}{websocket.url.path}" + (f"?{websocket.url.query}" if websocket.url.query else "")
    headers = forwarded_headers(websocket)
    for name in ("origin", "user-agent", "cookie"):
        if name in websocket.headers:
            headers[name.title()] = websocket.headers[name]
    try:
        upstream = await ws_connect(url, additional_headers=headers, open_timeout=10,
                                    ping_interval=None, max_size=None)
    except Exception:
        await websocket.accept()
        await websocket.close(code=1011, reason="Backend unavailable")
        return
    await websocket.accept()

    async def browser_to_backend() -> None:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
            if message.get("text") is not None:
                await upstream.send(message["text"])
            elif message.get("bytes") is not None:
                await upstream.send(message["bytes"])

    async def backend_to_browser() -> None:
        try:
            async for message in upstream:
                if isinstance(message, str):
                    await websocket.send_text(message)
                else:
                    await websocket.send_bytes(message)
        except ConnectionClosed:
            pass

    tasks = [asyncio.create_task(browser_to_backend()), asyncio.create_task(backend_to_browser())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await upstream.close()
        # pass the backend's close code on (e.g. 4401 = log in again)
        code = upstream.close_code if upstream.close_code and upstream.close_code != 1005 else 1000
        try:
            await websocket.close(code=code, reason=upstream.close_reason or "")
        except RuntimeError:
            pass  # the browser already went away


@app.websocket("/pbx/ws")
async def proxy_pbx(websocket: WebSocket):
    """Our own PBX (Settings → SIP নম্বর তালিকা → PBX সার্ভার): the browser softphone's SIP-over-WebSocket goes
    through this app's own address (its HTTPS), to Asterisk on the internal network. Asterisk checks the SIP login."""
    try:
        upstream = await ws_connect(PBX_WS_URL, subprotocols=["sip"], open_timeout=10, ping_interval=None,
                                    max_size=2 ** 20)
    except Exception:
        await websocket.accept(subprotocol="sip")
        await websocket.close(code=1011, reason="PBX unavailable")
        return
    await websocket.accept(subprotocol="sip")

    async def browser_to_pbx() -> None:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
            if message.get("text") is not None:
                await upstream.send(message["text"])
            elif message.get("bytes") is not None:
                await upstream.send(message["bytes"])

    async def pbx_to_browser() -> None:
        try:
            async for message in upstream:
                if isinstance(message, str):
                    await websocket.send_text(message)
                else:
                    await websocket.send_bytes(message)
        except ConnectionClosed:
            pass

    tasks = [asyncio.create_task(browser_to_pbx()), asyncio.create_task(pbx_to_browser())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await upstream.close()
        try:
            await websocket.close(code=1000)
        except RuntimeError:
            pass


@app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
def serve_app(path: str):
    try:
        requested = (DIST_DIR / path).resolve()
    except (OSError, ValueError):
        requested = DIST_DIR
    headers = {**SECURITY_HEADERS, "Content-Security-Policy": APP_CSP}
    if requested.is_relative_to(DIST_DIR) and requested.is_file():
        if path.startswith("assets/"):
            # file names carry a content hash: cache forever
            headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            headers["Cache-Control"] = "no-cache"
        return FileResponse(requested, headers=headers)
    if path.startswith("assets/"):
        return PlainTextResponse("Not Found", status_code=404, headers=headers)
    # every other path is a React route
    headers["Cache-Control"] = "no-cache"
    return Response(_index_html(), media_type="text/html; charset=utf-8", headers=headers)


_index_cache: dict[str, object] = {"mtime": None, "body": b""}


def _index_html() -> bytes:
    """index.html with the program-link domain in a <meta> tag, so the control panel writes share links
    for that domain (the page's CSP allows no inline script)."""
    index = DIST_DIR / "index.html"
    mtime = index.stat().st_mtime
    if _index_cache["mtime"] != mtime:
        body = index.read_bytes()
        if PUBLIC_LINK_BASE_URL:
            meta = f'<meta name="qf-public-base" content="{PUBLIC_LINK_BASE_URL}">'.encode()
            body = body.replace(b"</head>", meta + b"</head>", 1)
        _index_cache.update(mtime=mtime, body=body)
    return _index_cache["body"]


def _public_allowed(path: str) -> bool:
    if path.startswith(PUBLIC_PREFIXES) or PUBLIC_PAGES.match(path) or path == "/healthz":
        return True
    # the app's own top-level files (icons, manifest, service worker ...), never a directory
    name = path.rsplit("/", 1)[-1]
    return path.count("/") == 1 and "." in name and (DIST_DIR / name).is_file()


class _PublicDomainGate:
    """On the program-link domain only the public registration pages answer; the control panel, login and the
    staff API do not exist there (404), so outsiders cannot reach them through that address."""

    def __init__(self, inner) -> None:
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if SPLIT_DOMAINS and scope["type"] in ("http", "websocket"):
            host = ""
            for name, value in scope.get("headers") or []:
                if name == b"host":
                    host = value.decode("latin-1").split(":")[0].lower()
                    break
            if host == PUBLIC_HOST and (scope["type"] == "websocket" or not _public_allowed(scope["path"])):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                    return
                response = PlainTextResponse("Not Found", status_code=404, headers=SECURITY_HEADERS)
                await response(scope, receive, send)
                return
        await self.inner(scope, receive, send)


class _CompressStaticOnly:
    """gzip the app's own files; API answers are already compressed by the backend
    and uploads are images, so compressing those again only costs CPU."""

    def __init__(self, inner) -> None:
        self.inner = inner
        self.gzip = GZipMiddleware(inner, minimum_size=512, compresslevel=5)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not scope["path"].startswith(("/api/", "/uploads/")):
            await self.gzip(scope, receive, send)
        else:
            await self.inner(scope, receive, send)


asgi = _PublicDomainGate(_CompressStaticOnly(app))
