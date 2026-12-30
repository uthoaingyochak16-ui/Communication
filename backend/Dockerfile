FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
# the pip cache lives OUTSIDE the image (BuildKit cache mount): a changed requirements.txt downloads only what is new.
# ffmpeg for voice / call recordings comes from the imageio-ffmpeg package (app/ai_audio.py) — no apt ffmpeg (457 MB).
RUN --mount=type=cache,target=/root/.cache/pip pip install --upgrade pip && pip install -r requirements.txt

# the meaning-search model (multilingual-e5-small, ~120 MB) baked into the image: pinned revision + sha256 checked,
# a changed file stops the build. Its own layer before the code: downloaded once, cached on later builds.
ENV LOCAL_EMBED_DIR=/opt/models/multilingual-e5-small
COPY app/local_embed.py /opt/local_embed.py
RUN python /opt/local_embed.py --download && chmod -R a+rX /opt/models

# user + folders BEFORE the code: this layer stays cached, a code change rebuilds only the COPY below (was a new
# chown layer on every build). call_recordings is private (never served like /uploads): only the API streams it.
RUN groupadd --system app && useradd --system --gid app --home-dir /app app \
    && mkdir -p /app/uploads /app/call_recordings /app/pbx_link && chown app:app /app /app/uploads /app/call_recordings /app/pbx_link
COPY --chown=app:app . .

USER app

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"]

CMD ["sh", "-c", "python -m app.db_migrate && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' --no-access-log --workers ${WEB_CONCURRENCY:-2} --timeout-keep-alive 75 --timeout-graceful-shutdown 25"]
