param([string]$Python = $(if ($env:BANK_ANALYZER_PYTHON) { $env:BANK_ANALYZER_PYTHON } else { "python" }))
$ErrorActionPreference = "Stop"
$backend = Join-Path $PSScriptRoot "python"
Push-Location $backend
try {
    & $Python -m PyInstaller --noconfirm --clean bank-analyzer-backend.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)" }
    $destination = Join-Path $PSScriptRoot "python-dist"
    New-Item -ItemType Directory -Force -Path $destination | Out-Null
    Copy-Item -LiteralPath (Join-Path $backend "dist/bank-analyzer-backend.exe") -Destination $destination -Force
} finally {
    Pop-Location
}
