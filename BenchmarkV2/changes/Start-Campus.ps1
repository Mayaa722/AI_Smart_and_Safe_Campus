$ErrorActionPreference="Stop"
Set-Location $PSScriptRoot
$py=Join-Path $PSScriptRoot ".venv/Scripts/python.exe"
if (!(Test-Path $py)) { $py=Join-Path $PSScriptRoot "../Maya_Campus/.venv/Scripts/python.exe" }
if (!(Test-Path $py)) { throw "Install requirements in .venv first" }
$cache=Join-Path $PSScriptRoot "../Maya_Campus/runs/huggingface"
if (Test-Path $cache) { $env:HF_HOME=(Resolve-Path $cache).Path; $env:HF_HUB_OFFLINE="1" }
$env:OMP_NUM_THREADS="3"
$env:PYTHONUTF8="1"
if ($args[0] -eq "app") {
    & $py -B -m streamlit run app/streamlit_app.py --server.address=127.0.0.1 --server.port=8512 --server.headless=true --browser.gatherUsageStats=false
} else {
    & $py -B -m smartcampus.evaluation.benchmark @args
}
exit $LASTEXITCODE
