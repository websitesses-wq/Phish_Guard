$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting PhishGuard API on http://127.0.0.1:8000 ..."
$backend = Start-Process -FilePath "$Root\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--app-dir", "backend", "--host", "127.0.0.1", "--port", "8000" `
    -WorkingDirectory $Root -PassThru

Write-Host "Starting PhishGuard UI on http://localhost:5173 ..."
$frontend = Start-Process -FilePath "npm" `
    -ArgumentList "--prefix", "$Root\frontend", "run", "dev" `
    -WorkingDirectory $Root -PassThru

Write-Host "Press Ctrl+C to stop both services."
try {
    Wait-Process -Id $backend.Id, $frontend.Id
} finally {
    if (-not $backend.HasExited) { Stop-Process -Id $backend.Id -Force }
    if (-not $frontend.HasExited) { Stop-Process -Id $frontend.Id -Force }
}
