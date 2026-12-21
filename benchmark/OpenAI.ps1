param(
    [ValidateSet('check','write','judge')][string]$Stage='check',
    [string]$Lecture='data_analysis',
    [switch]$Live
)
$ErrorActionPreference='Stop'
$options=@('--writer','gpt-6-luna','--stage',$Stage,'--lecture',$Lecture)
if ($Live) { $options+='--live' }
& (Join-Path $PSScriptRoot 'Start-Campus.ps1') @options
exit $LASTEXITCODE
