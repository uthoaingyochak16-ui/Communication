# AI Agent (Hermes) — root Compose profile diye chalano / bondho / log

Hermes, MCP server, backend o frontend ekoi root Compose project-e. AI agent service-gulo `ai-agent` profile-e; secret-o root `.env.config`-e. Build recipe-r Dockerfile-gulo `ai-agent/docker/`-e thake. Build prompt: [prompt.md](prompt.md).
Puronno agent kivabe chole + ferar niyom: [legacy-notes/SETUP.md](legacy-notes/SETUP.md).
App-er bhetore page: **AI এজেন্ট → Hermes এজেন্ট (নতুন)** (Super Admin) — doc: `backend/app/docs/43-hermes-agent.md`.

## Ki kivabe jora

```
 guest ─► main app (social_bot) ──mode?──► legacy: puronno agent (default)
                                         ├► draft:  puronno agent uttor dey + Hermes draft (pathay na)
                                         └► auto:   Hermes uttor dey; timeout / somossa → puronno agent (kokhono duita na)
 main app ──http://hermes:8642 (API_SERVER_KEY)──► hermes ──► mcp-server:8765 ──► main app /api/hermes/tools/*
 hermes ──model──► main app /api/hermes/llm/v1 (QF_SERVICE_TOKEN) ──► app-er AI key (Claude/OpenAI/Gemini/Groq + backup)
 main app scheduler ──► daily report (sonkhya code, 2–3 line Hermes) ──► email outbox
```

| Jinish | Obostha |
| --- | --- |
| Hermes | Official image `nousresearch/hermes-agent:v0.23.0` (2026-11-05), digest pin — `docker/hermes/Dockerfile` |
| Model | `config/models.yaml` → `main_app`: app-er nijer AI key list (key app theke ber hoy na). Alada key lage na |
| MCP server | `mcp_server/server.py` — 7ta shudhu-porar tool, sob main app-er API diye; DB-r kono password/songjog nei |
| Network | `hermes` + `mcp-server`: `quantum_agent_net` + `quantum_internal`. Kono port host-e publish nei |
| Tool chalu / bondho | App-e **Hermes এজেন্ট → টুল**: Hermes-er 25ta + Foundation-er 7ta tool, protitar toggle. Khotikor default off (lal shotorkota diye chalu hoy). `hermes-sync` container protি 15 s-e Hermes-er config-e boshay (restart lage na). App na pele `config/hermes.base.yaml`-er fallback: sob khotikor off |
| Skill | `skills/` (customer-support, daily-report, data-analysis) — protibar chalur aage Git theke boshe |

## Prothombar (ekbar) — duita command

1. Main app deploy (notun migration `20261216_0086` chole; backup neya ache: `backups/pre-hermes-20261120.dump`):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\update-app.ps1
   ```
2. Hermes setup + chalu (key banay, root `.env.config` update kore, config render + check, root Compose profile diye build + start, health 200 porjonto opekkha):
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\ai-agent\scripts\setup.ps1
   ```
   Abar chalano nirapod: thaka key / token rakhe. Guest-reply mode bodlay na (default "পুরনো agent").
3. Niche "Porikkha" → sob thik hole page-e mode **"শুধু draft"** → kichudin draft dekhun → tarpor "স্বয়ংক্রিয়".

Hate korte chaile (script chara): app-e **Hermes এজেন্ট → সংযোগ → সংযোগ টোকেন বানান** → root `.env.config`-e `QF_SERVICE_TOKEN`;
নিজের random `API_SERVER_KEY` ekhanei ar page-er "Hermes API key" ghore; tarpor `render_config.py` + root Compose command.

## Chalu / bondho / log

```powershell
python ai-agent\scripts\render_config.py                          # config / skill bodlale age eta
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent up -d --build
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent ps
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent logs -f hermes
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent logs -f mcp-server
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent stop hermes hermes-sync mcp-server
```

Hermes bondho thakle mode "draft"/"auto" holeo guest puronno agent theke uttor pan (timeout por). Tobu bondho korar
aage page-e **জরুরি: পুরনো agent-এ ফিরুন** chapun.

## Porikkha

```powershell
# 1) sandbox: docker socket / host folder / secret nei; main app + mcp-server pouchay
Get-Content ai-agent\checks\sandbox_probe.py | docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent exec -T hermes python3 -

# 2) chalu tool-er talika — terminal / file / browser / web / memory thakbe na; mcp__qf__* 7ta thakbe
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent exec hermes hermes tools list --platform api_server
#    (2026-11-20 image-e jachai kora: api_server + cron platform-e web/browser/terminal/file/code/memory/cronjob ✗,
#     MCP qf = 7ta tool)

# 3) ekta proshno (app-e: Hermes এজেন্ট → পরীক্ষা), tarpor model + token
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent exec hermes hermes chat -q "Course fee koto?"
Get-Content ai-agent\checks\usage_report.py | docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent exec -T hermes python3 -
```
App-e token: Hermes এজেন্ট → সংযোগ ("আজ: … token") ar সেটিংস → Resource ব্যবহার.

## Local end-to-end test (live DB / ashol key / guest chara)

```powershell
python ai-agent\checks\e2e_local.py
```
Image duita build thakte hobe. Throwaway SQLite-e main app (source theke), nokol model, ar ashol `mcp-server` + `hermes` image
chalay; guest hoye proshno kore protiti dhap check kore (model proxy + main key, 7ta MCP tool, ticket, nijer registration
shudhu, tool log, token, sandbox, memory), sheshe sob muche fele. 2026-11-20: 22/22 PASS.

## Eval (25ta proshno, ashol model call — token khoroch hoy)

```powershell
docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent exec mcp-server python /app/eval/run_eval.py
```
`eval/questions.yaml` — skill / nirdeshona bodlale abar chalan. Proshno-gulo khosra; apni jachai kore thik korben.

## Backup (main app deploy-er aage — notun migration ache)

```powershell
docker exec quantum-communication-db-db-1 sh -c "pg_dump -U quantum_user -d quantum_communication_main -Fc -f /tmp/pre-hermes.dump"
docker cp quantum-communication-db-db-1:/tmp/pre-hermes.dump .
```

## Hermes version bodlano

`docker/hermes/Dockerfile`-e tag **ar** digest dutoi bodlan, release notes porun, tarpor `check_config.py` + sandbox probe.
mcp-server-er package: `mcp_server/requirements.txt` (sob `==` pin).
