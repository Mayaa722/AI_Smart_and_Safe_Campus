$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
$py=Join-Path $PSScriptRoot ".venv/Scripts/python.exe"
if (!(Test-Path $py)) { $py = (Get-Command python -ErrorAction Stop).Source }
$env:OMP_NUM_THREADS="3"
$env:PYTHONUTF8="1"
if ($args[0] -eq "setup") {
    if (!(Test-Path .env)) {Copy-Item .env.example .env}
    & $py -B -m smartcampus.evaluation.assets
    if ($LASTEXITCODE) {exit $LASTEXITCODE}
    & $py -B -m smartcampus.evaluation.benchmark --lecture all
} elseif ($args[0] -eq "app") {
    & $py -B -m streamlit run app/streamlit_app.py --server.address=127.0.0.1 --server.port=8512 --server.headless=true --browser.gatherUsageStats=false
} else {
    & $py -B -m smartcampus.evaluation.benchmark @args
}
exit $LASTEXITCODE
