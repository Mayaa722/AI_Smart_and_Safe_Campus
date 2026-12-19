[CmdletBinding()]
param([switch]$Cpu, [string]$Python = "python", [string]$Assets, [string[]]$Wheelhouse)
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    $venv = Join-Path $PSScriptRoot ".venv-education"
    $py = Join-Path $venv "Scripts\python.exe"
    if (!(Test-Path $py)) {
        & $Python -m venv $venv
        if ($LASTEXITCODE) { throw "Install 64-bit Python 3.13 and retry" }
    }
    $index = "cu126"
    if ($Cpu) { $index = "cpu" }
    $source = @()
    if ($Wheelhouse) {
        $source += "--no-index"
        foreach ($folder in $Wheelhouse) { $source += @("--find-links", (Resolve-Path $folder).Path) }
    } else {
        & $py -m pip install "torch==2.14.1+$index" --index-url "https://download.pytorch.org/whl/$index"
        if ($LASTEXITCODE) { throw "Torch installation failed for $index" }
    }
    & $py -m pip install @source "torch==2.14.1+$index" -r backend/requirements.txt -r search_service/requirements.txt
    if ($LASTEXITCODE) { throw "Dependency installation failed" }
    & $py -m pip check
    if ($LASTEXITCODE) { throw "Conflicting packages" }
    if (!$Cpu) {
        & $py -c "import torch; assert torch.cuda.is_available(), 'CUDA unavailable'"
        if ($LASTEXITCODE) { throw "Check the NVIDIA driver or use -Cpu" }
    }
    if (!$Assets) {
        $Assets = Join-Path $HOME ".smart_campus\models\education"
        & $py download_education_models.py $Assets
        if ($LASTEXITCODE) { throw "Model download failed" }
    }
    $Assets = (Resolve-Path $Assets).Path
    foreach ($file in @("embedding\pytorch_model.bin","reranker\model.safetensors")) {
        if (!(Test-Path (Join-Path $Assets $file))) { throw "Missing $file" }
    }
    if (!(Test-Path .env)) {
        $config = Get-Content .env.example -Raw
        foreach ($key in @("POSTGRES_PASSWORD","SEARCH_SERVICE_KEY","SAFETY_SERVICE_KEY",
                           "DEMO_PASSWORD_STUDENT","DEMO_PASSWORD_PROFESSOR","DEMO_PASSWORD_CLINIC",
                           "DEMO_PASSWORD_THERAPIST","DEMO_PASSWORD_SECURITY")) {
            $secret = & $py -c "import secrets; print(secrets.token_hex(32))"
            if ($LASTEXITCODE -or !$secret) { throw "Secret generation failed" }
            $config = $config.Replace("$key=", "$key=$secret")
        }
        if ($Cpu) { $config = $config.Replace("=cuda16","=cpu") }
        $config = $config.Replace("# SEARCH_ASSETS_DIR=", "SEARCH_ASSETS_DIR=" + $Assets.Replace('\','/'))
        [IO.File]::WriteAllText((Join-Path $PSScriptRoot ".env"), $config)
    } else {
        Write-Warning "Kept existing .env. Check SEARCH_EMBED, SEARCH_RANK and SEARCH_ASSETS_DIR ($Assets)."
    }
} finally { Pop-Location }

