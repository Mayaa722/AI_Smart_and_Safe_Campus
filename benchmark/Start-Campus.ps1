$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$python=Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (!(Test-Path $python)) { $python=(Get-Command python -ErrorAction Stop).Source }
& $python -B -m streamlit run app/streamlit_app.py --server.address=127.0.0.1 --server.port=8512 --server.headless=true --browser.gatherUsageStats=false
exit $LASTEXITCODE
