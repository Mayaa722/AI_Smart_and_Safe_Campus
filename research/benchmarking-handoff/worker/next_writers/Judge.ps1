param(
    [Parameter(Mandatory=$true)][ValidateSet('Claude','Gemini')][string]$Writer,
    [switch]$Live,
    [double]$CumulativeUsd,
    [ValidateRange(1,2147483647)][int]$CumulativeRequests,
    [ValidateRange(1,3)][int]$Concurrency
)
$ErrorActionPreference='Stop'
$python=(Resolve-Path "$PSScriptRoot/../../../../benchmark/.venv/Scripts/python.exe").Path
$env:OMP_NUM_THREADS='3'
$env:PYTHONUTF8='1'
if ($Writer -ieq 'Claude') { $Writer='Claude' } else { $Writer='Gemini' }
$runnerArgs = @('-B', '-u', 'prepare.py', $Writer)
if ($PSBoundParameters.ContainsKey('CumulativeUsd')) {
    $runnerArgs += @('--cumulative-usd', $CumulativeUsd.ToString([Globalization.CultureInfo]::InvariantCulture))
}
if ($PSBoundParameters.ContainsKey('CumulativeRequests')) {
    $runnerArgs += @('--cumulative-requests', $CumulativeRequests.ToString([Globalization.CultureInfo]::InvariantCulture))
}
if ($PSBoundParameters.ContainsKey('Concurrency')) {
    $runnerArgs += @('--concurrency', $Concurrency.ToString([Globalization.CultureInfo]::InvariantCulture))
}
if (!$Live) {
    $runnerArgs[2] = Join-Path $PSScriptRoot 'prepare.py'
    & $python @runnerArgs
    exit $LASTEXITCODE
}
# Refuse to queue a paid run behind any active worker.
$statePath=Join-Path $PSScriptRoot '../status.json'
$state=if (Test-Path $statePath) { Get-Content -Raw $statePath | ConvertFrom-Json }
if (($state.state -in 'checking inputs','running','waiting for quota') -and
    (Get-Process -Id $state.pid -ErrorAction SilentlyContinue)) { throw 'Another worker is active.' }
if (Test-Path "$PSScriptRoot/../pause-judge.flag") {throw 'Judging is paused.'}
$runnerArgs += '--live'
$process=Start-Process -FilePath $python -WorkingDirectory $PSScriptRoot -ArgumentList $runnerArgs -WindowStyle Hidden -PassThru
Write-Output "Requested $Writer validation (PID $($process.Id)). Confirm startup in Mission Control."
