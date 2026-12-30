# Our own Asterisk PBX

The `asterisk` service of this project's docker-compose. Everything is set up in the app: **Settings → SIP নম্বর তালিকা → PBX সার্ভার** (carrier / SIP trunk, public IP, Bangladeshi + foreign numbers, incoming calls, extensions, status). Nothing on the PBX is typed or edited by hand.

## How it runs (same server as the app — the default)

- `scripts/update-app.ps1` (or `docker compose ... up -d`) builds and starts the PBX with the app.
- The backend writes a sync token into the shared `pbx_link` volume at start-up; the PBX reads it and pulls its config from `http://backend:8000/api/pbx/sync` over the internal Docker network every 15 s, reloads Asterisk on a change and reports its status back.
- Browsers reach the PBX through the app's own address: `wss://<app>/pbx/ws` is forwarded by the frontend server to `asterisk:8088/ws` (internal only). So the PBX needs **no domain and no TLS certificate of its own**; the app's HTTPS (own domain or Cloudflare link) is used.
- Call audio (RTP) goes straight to the server's address. The public IP is set in the app or found by the PBX itself (`api.ipify.org`); for a LAN test, set the computer's LAN IP in the app.

## What the host needs

- Firewall / router: **UDP 10000–10199** (audio) and **5060 UDP/TCP** (carrier SIP; best limited to the carrier's IP). Port 8088 is never published.
- The app opened over HTTPS (browsers allow the microphone only there).
- Optional bind addresses in `.env.config`: `PBX_BIND_IP` (RTP, default `0.0.0.0`), `PBX_SIP_BIND_IP` (5060, default `0.0.0.0`).

## Optional: a PBX on another server with its own domain

Choose "আলাদা সার্ভারে, নিজস্ব ডোমেইনে" on the PBX page, press **টোকেন বানান** and put the lines it shows into that server's `.env.config` (`PBX_DOMAIN`, `PBX_TLS_BIND_IP=0.0.0.0`, `PBX_APP_URL=https://<app>`, `PBX_SYNC_TOKEN`). Put the domain's certificate in `pbx/certs/fullchain.pem` + `privkey.pem` (readable by UID/GID `100:101`), then:

```sh
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml up -d --build asterisk
```

WSS is then `wss://<PBX_DOMAIN>:8089/ws` (the entrypoint checks the certificate's name, expiry and key).

## Call rules (written by the app)

- Extensions 1000–1099 call each other; `600` = echo test.
- Out: Bangladeshi mobile (and landline if allowed); foreign numbers only to the country codes listed in the app, each call cut after the set minutes. At most `max_calls` outgoing calls at once. Nothing else is dialable.
- In: refused, or the chosen extensions ring together for 30 s.
- A call limit is not a capacity guarantee: the carrier's channels, CPU and uplink need a load test.

## Operations

```sh
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml ps asterisk
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml logs --tail 100 asterisk
```

Sync lines start with `[pbx-sync]`.
