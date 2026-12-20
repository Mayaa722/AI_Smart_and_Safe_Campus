[CmdletBinding()]
param([switch]$SearchOnly, [switch]$BackendOnly, [switch]$ExternalPostgres, [switch]$SeedDemo)
$ErrorActionPreference = "Stop"
if ($SearchOnly -and $BackendOnly) { throw "Choose one service" }
$py = Join-Path $PSScriptRoot ".venv-education\Scripts\python.exe"
if (!(Test-Path $py) -or !(Test-Path (Join-Path $PSScriptRoot ".env"))) { throw "Run Setup-Education.ps1 first" }
$search = $null
Push-Location $PSScriptRoot
try {
    if (!$SearchOnly) {
        if (!$ExternalPostgres) {
            docker compose up -d --wait db
            if ($LASTEXITCODE) { throw "Check Docker Desktop and the db health check" }
        }
        Set-Location (Join-Path $PSScriptRoot "backend")
        & $py -m alembic upgrade head
        if ($LASTEXITCODE) { throw "Database migration failed" }
        if ($SeedDemo) {
            & $py -m scripts.seed_demo_users
            if ($LASTEXITCODE) { throw "Demo seeding failed" }
        }
    }
    if (!$BackendOnly) {
        Set-Location (Join-Path $PSScriptRoot "search_service")
        $params = @("-m","uvicorn","main:app","--host","127.0.0.1","--port","8200","--workers","1","--no-access-log")
        if ($SearchOnly) {
            & $py @params
            if ($LASTEXITCODE) { throw "Search stopped with errors" }
            return
        }
        $port = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback,8200)
        try { $port.Start() } finally { $port.Stop() }
        $search = Start-Process -FilePath $py -ArgumentList $params -WorkingDirectory (Get-Location).Path -WindowStyle Hidden -PassThru -RedirectStandardError (Join-Path $PSScriptRoot "education-search.log")
        $deadline = (Get-Date).AddMinutes(6)
        while ($true) {
            if ($search.HasExited -or (Get-Date) -gt $deadline) { throw "Search failed. Check education-search.log" }
            try {
                if ((Invoke-RestMethod http://127.0.0.1:8200/health -TimeoutSec 3).status -eq "ok") { break }
            } catch { Start-Sleep -Seconds 2 }
        }
    }
    Set-Location (Join-Path $PSScriptRoot "backend")
    & $py -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
    if ($LASTEXITCODE) { throw "Backend stopped with errors" }
} finally {
    if ($search -and !$search.HasExited) {
        if ($PSVersionTable.PSVersion.Major -ge 7) {
            $search.Kill($true)
        } else {
            taskkill.exe /PID $search.Id /T /F | Out-Null
            if ($LASTEXITCODE) { Write-Warning "Check the search process and port 8200 before restarting." }
        }
    }
    Pop-Location
}
