# Docker update + the SAME Cloudflare link.
#   powershell -ExecutionPolicy Bypass -File .\scripts\update-app.ps1              (app update, link kept)
#   powershell -ExecutionPolicy Bypass -File .\scripts\update-app.ps1 -OnlyTunnel  (no app update: show / fix the link)
#   powershell -ExecutionPolicy Bypass -File .\scripts\update-app.ps1 -SkipAgent   (app only, Hermes agent left as is)
#
# The app update also updates the optional Hermes agent (ai-agent/: MCP tools, config, skills) when its
# credentials are present in the root .env.config - one Compose project and one update command.
#
# The quick tunnel points at http://127.0.0.1:8082, so restarting the app does NOT change its link. This script
# therefore never restarts a tunnel that still works; only a dead one (PC restarted, process gone, link expired)
# is started again - and only then the link changes.
param([switch]$OnlyTunnel, [switch]$SkipAgent)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$Cloudflared = "C:\Program Files (x86)\cloudflared\cloudflared.exe"
$Log = "cloudflared.log"
$Compose = @("--env-file", ".env.config", "-f", "docker-compose.yml", "-f", "docker-compose.prod.yml")

function Test-Url([string]$Url, [int]$Tries = 1, [int]$Timeout = 10) {
    for ($i = 0; $i -lt $Tries; $i++) {
        try {
            if ((Invoke-WebRequest $Url -UseBasicParsing -TimeoutSec $Timeout).StatusCode -eq 200) { return $true }
        } catch { }
        if ($i -lt $Tries - 1) { Start-Sleep -Seconds 3 }
    }
    return $false
}

function Get-TunnelLink {
    if (-not (Test-Path $Log)) { return $null }
    $hit = Select-String -Path $Log -Pattern "https://[a-z0-9-]+\.trycloudflare\.com" | Select-Object -Last 1
    if ($hit) { return $hit.Matches[0].Value }
    return $null
}

# -- 1. the app ----------------------------------------------------------
if (-not $OnlyTunnel) {
    Write-Host "App build hocche..." -ForegroundColor Cyan
    # one image at a time: Docker has little RAM (.wslconfig); two builds side by side ran out of memory and swapped
    # (frontend 11 min instead of ~1). Unchanged parts come from the build cache.
    foreach ($svc in @("backend", "frontend")) {
        $t = Get-Date
        docker compose @Compose build $svc
        if ($LASTEXITCODE -ne 0) { Write-Host "$svc build hoyni - upore error dekhun." -ForegroundColor Red; exit 1 }
        Write-Host ("{0} build: {1:N0} second" -f $svc, ((Get-Date) - $t).TotalSeconds) -ForegroundColor DarkGray
    }
    # meilisearch = the AI's search engine (a ready image, nothing to build); started / kept running here
    docker compose @Compose up -d --no-deps meilisearch backend frontend
    if ($LASTEXITCODE -ne 0) { Write-Host "App chalu hoyni - upore error dekhun." -ForegroundColor Red; exit 1 }
    # our own PBX (Settings -> SIP number list -> PBX server): built + started with the app, set up from the app's page.
    # A PBX problem never stops the app update.
    $t = Get-Date
    docker compose @Compose build asterisk
    if ($LASTEXITCODE -eq 0) {
        docker compose @Compose up -d --no-deps asterisk
        Write-Host ("PBX (asterisk): {0:N0} second" -f ((Get-Date) - $t).TotalSeconds) -ForegroundColor DarkGray
    } else {
        Write-Host "PBX build hoyni - app chalu thakbe; dekhun: docker compose $($Compose -join ' ') build asterisk" -ForegroundColor Yellow
    }
    Write-Host "App chalu howar opekkha (database update thakle ektu shomoy lage)..." -ForegroundColor Cyan
    if (-not (Test-Url "http://127.0.0.1:8082/api/health" -Tries 60 -Timeout 5)) {
        Write-Host "App 3 minute-eo chalu hoyni. Dekhun: docker compose $($Compose -join ' ') logs --tail 80 backend" -ForegroundColor Red
        exit 1
    }
    Write-Host "App chalu: http://127.0.0.1:8082/admin" -ForegroundColor Green
    # nightly database backup (its own small container; the database itself is not touched)
    docker compose --env-file .env.config -f docker-compose.db.yml up -d --build --no-deps db-backup
    if ($LASTEXITCODE -ne 0) { Write-Host "Protidiner backup chalu hoyni - upore error dekhun (app cholche)." -ForegroundColor Yellow }

    # -- 1b. the optional Hermes agent (same Compose project, ai-agent profile). -SkipAgent = app only.
    $AgentDir = "ai-agent"
    $AgentCompose = @("--env-file", ".env.config", "-f", "docker-compose.yml",
        "-f", "docker-compose.prod.yml", "--profile", "ai-agent")
    $LegacyCompose = @("--env-file", ".env.config", "-p", "quantum-ai-agent",
        "-f", "docker-compose.yml", "--profile", "ai-agent")
    $envLines = if (Test-Path ".env.config") { Get-Content ".env.config" } else { @() }
    $hasServiceToken = [bool]($envLines | Where-Object { $_ -match '^\s*QF_SERVICE_TOKEN\s*=\s*\S' })
    $hasApiKey = [bool]($envLines | Where-Object { $_ -match '^\s*API_SERVER_KEY\s*=\s*\S' })
    if ($SkipAgent) {
        Write-Host "Hermes agent update badh (-SkipAgent)." -ForegroundColor Yellow
    } elseif (-not ($hasServiceToken -and $hasApiKey)) {
        Write-Host "Hermes agent setup kora nei (.env.config-e token/key nei) - shudhu app update holo. Setup: .\ai-agent\scripts\setup.ps1" -ForegroundColor Yellow
    } else {
        Write-Host "Hermes agent update hocche (config + skill + MCP tool)..." -ForegroundColor Cyan
        python (Join-Path $AgentDir "scripts\render_config.py")
        if ($LASTEXITCODE -ne 0) { Write-Host "Hermes config render hoyni - upore error dekhun. App cholche, Hermes ager version-e." -ForegroundColor Red; exit 1 }
        python (Join-Path $AgentDir "checks\check_config.py") | Select-Object -Last 1
        if ($LASTEXITCODE -ne 0) { Write-Host "Hermes config check fail - Hermes update kora holo na (app cholche). python ai-agent\checks\check_config.py" -ForegroundColor Red; exit 1 }
        docker compose @LegacyCompose down
        if ($LASTEXITCODE -ne 0) { Write-Host "Purono Hermes Compose project stop hoyni - app cholche, Hermes update kora holo na." -ForegroundColor Red; exit 1 }
        docker compose @AgentCompose up -d --build
        if ($LASTEXITCODE -ne 0) { Write-Host "Hermes chalu hoyni. Dekhun: docker compose $($AgentCompose -join ' ') logs --tail 80 hermes" -ForegroundColor Red; exit 1 }
        $ok = $false
        for ($i = 0; $i -lt 30 -and -not $ok; $i++) {
            Start-Sleep -Seconds 4
            # Windows PowerShell 5.1 + "Stop": a native command's stderr (Hermes not up yet) would end the script
            try {
                $h = docker compose @AgentCompose exec -T hermes python3 -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8642/health',timeout=3).status)" 2>$null
            } catch { $h = "" }
            $ok = ($h -match "200")
        }
        if (-not $ok) { Write-Host "Hermes /health 200 dey ni. Dekhun: docker compose $($AgentCompose -join ' ') logs --tail 80 hermes" -ForegroundColor Red; exit 1 }
        Write-Host "Hermes agent chalu (notun tool + config)." -ForegroundColor Green
    }
}

# -- 2. the tunnel: keep a working one (same link), start a new one only if it is dead --
$running = @(Get-CimInstance Win32_Process -Filter "Name='cloudflared.exe'" | Where-Object { $_.CommandLine -like "*cloudflared.log*" })
$link = Get-TunnelLink
if ($running.Count -gt 0 -and $link -and (Test-Url "$link/api/health" -Tries 5 -Timeout 15)) {
    Write-Host ""
    Write-Host "Cloudflare link AGER TAI (bodlay ni):" -ForegroundColor Green
    Write-Host "  $link/admin" -ForegroundColor Green
    exit 0
}

Write-Host "Cloudflare link kaj korchhe na - notun tunnel chalu korchi (link bodlabe)..." -ForegroundColor Yellow
$running | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }   # only the tunnel started by this README / script
Start-Sleep -Seconds 2
Remove-Item $Log -ErrorAction SilentlyContinue
Start-Process -FilePath $Cloudflared -ArgumentList "tunnel", "--url", "http://127.0.0.1:8082", "--no-autoupdate", "--logfile", $Log -WindowStyle Hidden
for ($i = 0; $i -lt 30 -and -not (Get-TunnelLink); $i++) { Start-Sleep -Seconds 1 }
$link = Get-TunnelLink
if (-not $link) { Write-Host "Notun link pawa jayni - cloudflared.log dekhun." -ForegroundColor Red; exit 1 }
Test-Url "$link/api/health" -Tries 10 -Timeout 15 | Out-Null   # a new link needs a few seconds to start answering
Write-Host ""
Write-Host "NOTUN Cloudflare link:" -ForegroundColor Yellow
Write-Host "  $link/admin" -ForegroundColor Yellow
