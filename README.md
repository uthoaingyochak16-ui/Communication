# Quantum Foundation CRM

A web CRM for Quantum Foundation: guests, programs and registrations, follow-ups, a shared social inbox, calls and reports
in one place, with AI assistants for the staff and for guest messages. The interface is in Bangla.

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.139-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

> [!IMPORTANT]
> `.env.config` (passwords and keys) is not in this repository. Make your own from [Configuration](#configuration) and never commit it.

## Contents

- [Features](#features)
- [Architecture](#architecture)
- [Project structure](#project-structure)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Updating](#updating)
- [Daily operations](#daily-operations)
- [Backup and restore](#backup-and-restore)
- [Optional services](#optional-services)
- [Development](#development)
- [Security](#security)
- [Troubleshooting](#troubleshooting)
- [More documentation](#more-documentation)

## Features

| Area | What it does |
| --- | --- |
| **Guests and follow-ups** | One profile per guest across all programs, leads and tasks, follow-up dates, call history |
| **Programs** | Program pages, registration forms, SSLCommerz payment, share links, registration sheets |
| **Social inbox** | Messenger, Instagram, WhatsApp and Telegram messages; Facebook, Instagram and YouTube comments; Lead Ads |
| **Social Agent** | Answers guests from the team's own knowledge base and hands over to staff when it is not sure |
| **AI Assistant** | Finds data, explains the software and prepares changes for staff; a change runs only after the person confirms it |
| **Knowledge base** | Questions and answers, sheets, variables, files and taught rules, used by both AIs |
| **Calls** | Browser calls through a SIP trunk or the built-in Asterisk PBX, recordings, AI summaries, billing |
| **Reports** | Daily reports, performance, funnel and source analysis, daily change log |
| **Access control** | Groups, roles, per-user permissions, temporary access |

## Architecture

```mermaid
flowchart LR
    U[Browser] -->|HTTPS| F[frontend<br/>React app + proxy]
    S[Meta / Telegram] -->|webhooks| F
    F -->|/api, /uploads| B[backend<br/>FastAPI + scheduler]
    F -->|/pbx/ws| P[asterisk<br/>PBX]
    B --> D[(PostgreSQL 16)]
    B --> M[Meilisearch]
    B --> A[AI providers]
    P -->|config sync| B
    H[Hermes agent<br/>optional] --> B
```

| Service | Compose file | Role |
| --- | --- | --- |
| `frontend` | `docker-compose.yml` | Serves the built React app and forwards API, upload and PBX traffic. The app's public entry point |
| `backend` | `docker-compose.yml` | API, scheduled jobs and AI. Reachable directly only from the host itself |
| `meilisearch` | `docker-compose.yml` | Search over the knowledge base. Internal network only |
| `asterisk` | `docker-compose.yml` | Phone calls. Set up from the app |
| `db` | `docker-compose.db.yml` | PostgreSQL, in its own Compose project so an app update never touches it |
| `db-backup` | `docker-compose.db.yml` | One database backup every night |
| `hermes`, `hermes-sync`, `hermes-seed`, `mcp-server` | `docker-compose.yml`, profile `ai-agent` | Optional Hermes AI agent |

`docker-compose.prod.yml` adds the production settings. Always use it together with `docker-compose.yml`.

## Project structure

```text
.
├── backend/
│   ├── app/                  FastAPI application
│   │   ├── agent/            AI Assistant and its tools
│   │   ├── routers/          API endpoints
│   │   └── docs/             In-app user guide (Bangla)
│   └── migrations/           Alembic database migrations
├── frontend/
│   ├── src/                  React application
│   └── server/               Server for the built app, proxy to the backend
├── pbx/                      Asterisk PBX image and configuration
├── ai-agent/                 Optional Hermes agent and MCP server
├── scripts/                  Update script, settings check, SQL helpers
├── docker-compose.yml        Application services
├── docker-compose.prod.yml   Production settings
├── docker-compose.db.yml     Database and nightly backup
└── .env.config               Settings and secrets
```

## Requirements

- Docker with Compose v2 (Docker Desktop on Windows)
- About 4 GB of memory for the database's default settings, plus memory for the app
- A domain with HTTPS, or a Cloudflare tunnel. Production refuses a public address without `https://`
- For calls: UDP 10000–10199 and port 5060 (UDP/TCP) open on the host

The commands below are for PowerShell, run from the project folder. The `docker compose` commands are the same on Linux.

## Installation

**1. Get the code**

```powershell
git clone <repository-url> quantum-communication
cd quantum-communication
```

**2. Fill in `.env.config`** as described in [Configuration](#configuration), then check it (needs Python on the host):

```powershell
python scripts/preflight.py
```

**3. Start the database.** This must come first: it also creates the network the app uses.

```powershell
docker compose --env-file .env.config -f docker-compose.db.yml up -d
```

**4. Start the application**

```powershell
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

Database migrations run by themselves each time the backend starts.

**5. Check it**

```powershell
curl.exe http://127.0.0.1:8082/api/health
```

Open `http://127.0.0.1:8082/admin` and sign in with `INITIAL_ADMIN_EMAIL` and `INITIAL_ADMIN_PASSWORD`. This first account
is created only on an empty database. Change its password after the first login.

> [!NOTE]
> The examples use port `8082`. It comes from `FRONTEND_HOST_PORT`; without that setting the port is `8080`.

## Configuration

All settings are in `.env.config`.

### Required

| Setting | Purpose |
| --- | --- |
| `DOMAIN` | Public host name, without `https://` |
| `PUBLIC_BASE_URL` | Public address, with `https://` |
| `CORS_ORIGINS` | Allowed web addresses, with `https://`; `localhost` is refused in production |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Database login and name |
| `JWT_SECRET` | Signs logins. At least 48 random characters |
| `VAULT_MASTER_KEY` | Encrypts the keys and tokens saved in the database. Random, and different from `JWT_SECRET` |
| `MEILI_MASTER_KEY` | Search engine password. At least 16 random characters |
| `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD` | The first admin account |

Make a random value:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

> [!WARNING]
> Keep a safe copy of `VAULT_MASTER_KEY`. If it is lost or changed, the saved API keys and tokens can no longer be read.

### Optional

| Setting | Default | Purpose |
| --- | --- | --- |
| `FRONTEND_HOST_PORT` | `8080` | Port of the app on the host |
| `BACKEND_HOST_PORT` | `8000` | Port of the API, on the host only |
| `WEB_CONCURRENCY` | `2` | Number of backend processes |
| `MEDIA_DIR` | Docker volumes | Folder for pictures, audio, video and call recordings |
| `BACKUP_DIR` | `quantum-backups` in the user's folder | Folder for the nightly backups |
| `EXTRA_ALLOWED_HOSTS` | empty | More host names, each starting with a comma, such as `,*.trycloudflare.com` |
| `PUBLIC_LINK_BASE_URL`, `ADMIN_BASE_URL` | empty | Separate addresses for public program links and the admin panel |
| `AI_PROVIDER`, `AI_MODEL`, `AI_API_KEY` | see Compose file | First AI key. It can also be set in the app |
| `SSLCOMMERZ_*` | sandbox | Payment gateway. It can also be set in the app |

AI keys, social accounts and phone lines are managed in the app under **সেটিংস**. Every other variable and its
default is in the Compose files.

## Updating

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\update-app.ps1
```

The script builds and restarts the app, waits until it is healthy, starts the PBX and the nightly backup, updates Hermes when
it is set up, and keeps a working Cloudflare link. It expects the app on port `8082`.

| Option | Effect |
| --- | --- |
| `-OnlyTunnel` | Shows or repairs the Cloudflare link without updating the app |
| `-SkipAgent` | Updates the app and leaves Hermes as it is |

By hand, or on Linux:

```powershell
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml build backend frontend
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml up -d --no-deps meilisearch backend frontend
```

> [!IMPORTANT]
> An update can bring database migrations. [Make a backup](#backup-and-restore) first.

## Daily operations

**Status of the containers**

```powershell
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml ps
```

**Backend logs**

```powershell
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml logs --tail 200 backend
```

**Current database migration**

```powershell
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml exec backend alembic current
```

**Restart the app**

```powershell
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml restart backend frontend
```

**Stop the app**

```powershell
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml stop
```

**Stop the database** (stop the app first)

```powershell
docker compose --env-file .env.config -f docker-compose.db.yml stop
```

### Temporary public link (Cloudflare quick tunnel)

Needs `cloudflared` on the host and `,*.trycloudflare.com` in `EXTRA_ALLOWED_HOSTS`.

```powershell
& "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel --url http://127.0.0.1:8082 --no-autoupdate --logfile .\cloudflared.log
```

The link changes each time the tunnel starts again. Webhooks such as Messenger's must then get the new address, so use a
fixed domain in production.

## Backup and restore

### Nightly backup

`db-backup` saves one file every night after 02:00, by default in `%USERPROFILE%\quantum-backups`. Set `BACKUP_DIR` to a
folder on another disk if you can. Docker Desktop cannot write to a USB drive. Old files are not removed automatically.

Check that the last backup worked (`backup ok`):

```powershell
docker logs --tail 5 quantum-communication-db-db-backup-1
```

### Backup now

These commands use the user and database name `quantum_user` and `quantum_communication_main`. Change them if your
`.env.config` differs.

```powershell
docker exec quantum-communication-db-db-1 sh -c "pg_dump -U quantum_user -d quantum_communication_main -Fc -f /tmp/backup.dump"
```

```powershell
docker cp quantum-communication-db-db-1:/tmp/backup.dump .\backup.dump
```

### Restore

Restore into a **new** database, so the current one stays as it is:

```powershell
docker cp .\backup.dump quantum-communication-db-db-1:/tmp/restore.dump
```

```powershell
docker exec quantum-communication-db-db-1 createdb -U quantum_user quantum_restored
```

```powershell
docker exec quantum-communication-db-db-1 pg_restore -U quantum_user -d quantum_restored --no-owner /tmp/restore.dump
```

Then set `POSTGRES_DB=quantum_restored` in `.env.config` and start the app again with the command from step 4 of the
installation.

### Media files

Database backups do **not** contain pictures, audio, video or call recordings. To keep those in a normal folder, copy them
before changing the setting:

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\quantum-storage"
```

```powershell
docker cp quantum-communication-backend-1:/app/uploads "$env:USERPROFILE\quantum-storage\uploads"
```

```powershell
docker cp quantum-communication-backend-1:/app/call_recordings "$env:USERPROFILE\quantum-storage\call_recordings"
```

Set `MEDIA_DIR=C:/Users/<you>/quantum-storage` and update the app. The old volumes are kept. On Linux the container's user must
own the folder: find its ID with `docker exec quantum-communication-backend-1 id`, then use `chown -R`.

## Optional services

### Asterisk PBX

It starts with the app and is set up under **সেটিংস → SIP নম্বর তালিকা → PBX সার্ভার**. It needs no domain or certificate of
its own. Details: [pbx/README.md](./pbx/README.md).

### Hermes AI agent

First-time setup, after the app is running:

```powershell
powershell -ExecutionPolicy Bypass -File .\ai-agent\scripts\setup.ps1
```

After that `update-app.ps1` updates it together with the app. A Super Admin manages it under **AI এজেন্ট → Hermes এজেন্ট**.
Details: [ai-agent/README.md](./ai-agent/README.md).

Logs, and stopping it:

```powershell
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent logs -f hermes
```

```powershell
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent stop hermes hermes-sync mcp-server
```

## Development

Frontend with live reload, using a backend that is already running:

```powershell
cd frontend
npm ci
$env:VITE_API_TARGET = "http://127.0.0.1:8000"
npm run dev
```

Set the port to your `BACKEND_HOST_PORT`. Everything you change this way goes to that backend's database, so use a test copy,
never production.

| Task | Command |
| --- | --- |
| Build the frontend | `npm run build` in `frontend/` |
| Lint the frontend | `npm run lint` in `frontend/` |
| One regression check | `python backend/regression/check_<name>.py` |
| All regression checks | `python backend/regression/run_all.py` |

The regression checks use a temporary SQLite database and a fake AI provider. They are kept on the development computer and
are not part of this repository.

**Rules for changes**

- A model change ships with its Alembic migration: additive, safe to run twice, and with a working `downgrade`.
- A feature change also updates the in-app guide in `backend/app/docs/`.
- A fixed bug gets a regression check.

## Security

- Containers run without extra Linux privileges, and the database and search engine have no public port.
- API keys and tokens saved in the app are encrypted with `VAULT_MASTER_KEY`.
- Production does not start with weak secrets, a default admin password or a public address without HTTPS.
- API documentation pages (`/docs`, `/redoc`) are off in production.
- If a key leaks, make a new one at its provider at once. Deleting it from the file is not enough, because Git keeps the history.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| `network quantum_internal ... not found` | Start the database first (installation, step 3) |
| `Set ... in your env file` | A required setting is missing in `.env.config` |
| The backend keeps restarting | Read the backend logs. In production, unsafe settings stop it on purpose; run `scripts/preflight.py` |
| `Invalid host header` | Add the host name to `DOMAIN` or `EXTRA_ALLOWED_HOSTS`, then start the app again |
| No new social messages arrive | The webhook address in the Meta app must match the current public address |
| No sound in calls | Open UDP 10000–10199, open the app over HTTPS, and check the public IP on the PBX page |

## More documentation

- **User guide:** in the app under **সেটিংস → সফটওয়্যার ডকুমেন্টেশন**; its source is [backend/app/docs](./backend/app/docs)
- **Server guide,** including moving the AI's training to another server:
  [90-system-operations.md](./backend/app/docs/90-system-operations.md)
- **PBX:** [pbx/README.md](./pbx/README.md)
- **Hermes agent:** [ai-agent/README.md](./ai-agent/README.md)
