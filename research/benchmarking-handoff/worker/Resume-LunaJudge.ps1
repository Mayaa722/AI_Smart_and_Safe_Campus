$ErrorActionPreference = 'Stop'
$python = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..\benchmark\.venv\Scripts\python.exe')).Path
$env:OMP_NUM_THREADS='3'
$env:PYTHONUTF8='1'
if (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'pause-judge.flag')) {throw 'Pause flag present. Remove it only when ready to resume.'}
$proc = Start-Process -FilePath $python -WorkingDirectory $PSScriptRoot -ArgumentList '-B','-u','judge_three.py','--live' -WindowStyle Hidden -PassThru
Write-Output "Luna judge startup requested ($($proc.Id)). Check status.json."
