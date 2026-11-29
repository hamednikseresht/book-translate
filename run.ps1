# Persian Book Translator: starts the web app at http://127.0.0.1:8765
Set-Location $PSScriptRoot
if (-not (Test-Path .env)) { Copy-Item .env.example .env; Write-Host "Created .env - add API keys on the Providers page or in .env." }
if (-not (Test-Path translator/web/dist/index.html)) {
    if (Get-Command npm -ErrorAction SilentlyContinue) {
        Write-Host "Building the web interface (first run only)..."
        Push-Location ui; npm install --no-audit --no-fund; npm run build; Pop-Location
    } else {
        Write-Host "Node.js not found: using the simple interface. Install Node.js and re-run to get the full UI."
    }
}
Start-Process "http://127.0.0.1:8765"
python -m translator
