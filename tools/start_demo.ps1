# Demo ortamını proje kökünden başlatır. Önceki ortam ayarını çıkışta geri yükler.
$previousConfig = $env:NETNABIZ_CONFIG
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $python = Join-Path (Get-Location) "venv\Scripts\python.exe"
    & $python -m tools.prepare_demo
    if ($LASTEXITCODE -ne 0) { throw "Demo verisi hazırlanamadı." }
    $env:NETNABIZ_CONFIG = (Resolve-Path "data/demo/config.toml").Path
    Write-Host "Demo ortamı açılıyor. Tarayıcıda http://127.0.0.1:8000 adresini açın."
    & $python -m uvicorn backend.main:app --no-access-log
} finally {
    $env:NETNABIZ_CONFIG = $previousConfig
    Pop-Location
}
