# Hermes agent - one-time setup + start, AFTER the main app is deployed with the Hermes code (migration 20261216_0086).
#
#   powershell -ExecutionPolicy Bypass -File .\ai-agent\scripts\setup.ps1
#
# What it does (safe to run again):
#   1. uses the root .env.config (the only environment file)
#   2. API_SERVER_KEY: a new random key if empty; saved in the main app too (Hermes agent page -> "Hermes API key")
#   3. QF_SERVICE_TOKEN: a new token from the main app if empty (only its hash is kept in the app)
#   4. renders the Hermes config, runs the offline check, builds + starts the agent containers, waits for health
# The guest-reply mode is NOT changed (stays as set on the page - "old agent" by default). Nothing is sent to anyone.
$ErrorActionPreference = "Stop"
$agent = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$repo = Split-Path -Parent $agent
$envFile = Join-Path $repo ".env.config"
$backend = "quantum-communication-backend-1"
$Compose = @("--env-file", $envFile, "-f", (Join-Path $repo "docker-compose.yml"),
  "-f", (Join-Path $repo "docker-compose.prod.yml"), "--profile", "ai-agent")
$LegacyCompose = @("--env-file", $envFile, "-p", "quantum-ai-agent",
  "-f", (Join-Path $repo "docker-compose.yml"), "--profile", "ai-agent")

function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Fail($t) { Write-Host "STOP: $t" -ForegroundColor Red; exit 1 }

Step "main app has the Hermes code?"
$probe = docker exec $backend python -c "import app.hermes_agent; print('ok')" 2>$null
if ($probe -ne "ok") { Fail "backend-e Hermes code nei - age deploy korun: powershell -ExecutionPolicy Bypass -File .\scripts\update-app.ps1" }
$head = docker exec $backend sh -c "cd /app && python -m alembic current 2>/dev/null"
if (-not ($head -match "20261216_0086")) { Fail "migration 20261216_0086 chaleni (alembic current: $head)" }
Write-Host "ok (alembic: $head)"

Step "root .env.config"
if (-not (Test-Path $envFile)) { Fail "root .env.config nei - age .env.example copy kore main app-er setting fill korun" }
$lines = [System.Collections.Generic.List[string]](Get-Content $envFile -Encoding UTF8)
function Get-Val($name) { foreach ($l in $lines) { if ($l -like "$name=*") { return $l.Substring($name.Length + 1).Trim() } }; return "" }
function Set-Val($name, $value) {
  for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -like "$name=*") { $lines[$i] = "$name=$value"; return } }
  $lines.Add("$name=$value")
}

$apiKey = Get-Val "API_SERVER_KEY"
if (-not $apiKey) {
  $bytes = New-Object byte[] 36
  [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
  $apiKey = "hsk_" + ([Convert]::ToBase64String($bytes) -replace '[+/=]', '')
  Set-Val "API_SERVER_KEY" $apiKey
  Write-Host "API_SERVER_KEY: new random key"
}
$needToken = -not (Get-Val "QF_SERVICE_TOKEN")

# script + key go in on stdin (never on a command line); the app stores the key encrypted, and returns a new token if asked
$want = if ($needToken) { "True" } else { "False" }
$py = @"
KEY = '$apiKey'
NEW = $want
from app.database import SessionLocal
from app import hermes_agent as ha
with SessionLocal() as db:
    ha.set_api_key(db, KEY)
    token = ha.new_service_token(db) if NEW else ''
    db.commit()
print(token)
"@
$token = ($py | docker exec -i $backend python -)
if ($LASTEXITCODE -ne 0) { Fail "main app-e key rakha gelo na" }
if ($needToken) {
  if (-not ($token -match "^qfh_")) { Fail "service token pawa gelo na" }
  Set-Val "QF_SERVICE_TOKEN" $token.Trim()
  Write-Host "QF_SERVICE_TOKEN: new token from the main app"
}
[System.IO.File]::WriteAllLines($envFile, $lines, (New-Object System.Text.UTF8Encoding $false))
Write-Host "Hermes API key saved in the main app; root .env.config updated (values not shown)"

Step "config + offline check"
python (Join-Path $agent "scripts\render_config.py")
if ($LASTEXITCODE -ne 0) { Fail "render_config" }
python (Join-Path $agent "checks\check_config.py") | Select-Object -Last 1
if ($LASTEXITCODE -ne 0) { Fail "check_config failed" }

Step "remove old separate Compose project (keep Hermes data volume)"
docker compose @LegacyCompose down
if ($LASTEXITCODE -ne 0) { Fail "old Hermes containers stop kora jayni" }

Step "build + start (main Compose project, ai-agent profile)"
docker compose @Compose up -d --build
if ($LASTEXITCODE -ne 0) { Fail "docker compose up" }

Step "health"
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
  Start-Sleep -Seconds 4
  $h = docker compose @Compose exec -T hermes python3 -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8642/health',timeout=3).status)" 2>$null
  if ($h -match "200") { $ok = $true; break }
}
docker compose @Compose ps
if (-not $ok) { Fail "Hermes /health 200 dey ni - log: docker compose --env-file .env.config -f docker-compose.yml -f docker-compose.prod.yml --profile ai-agent logs --tail 80 hermes" }
$mode = ("from app.database import SessionLocal`nfrom app import hermes_agent as ha`nprint(ha.mode(SessionLocal()))" | docker exec -i $backend python -)
Write-Host "`nHermes cholche. Page: AI agent -> Hermes agent -> test. Guest-reply mode bodlano hoyni (ekhono: $mode)." -ForegroundColor Green
