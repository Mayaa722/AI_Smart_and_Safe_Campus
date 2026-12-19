[CmdletBinding()]
param([switch]$Postgres)
$ErrorActionPreference = "Stop"
$py = Join-Path $PSScriptRoot ".venv-education\Scripts\python.exe"
$oldPath = $env:PYTHONPATH
Push-Location $PSScriptRoot
try {
    $env:PYTHONPATH = $PSScriptRoot
    Set-Location search_service
    & $py -m pytest -q tests ../smartcampus/tests
    if ($LASTEXITCODE) { throw "Search or request suite failed" }
    if ($Postgres) {
        Set-Location ../backend
        $cases = Get-ChildItem tests/test_education*.py | ForEach-Object { $_.FullName }
        & $py -m pytest -q @cases
        if ($LASTEXITCODE) { throw "Education database tests failed" }
    }
} finally {
    $env:PYTHONPATH = $oldPath
    Pop-Location
}

