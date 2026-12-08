$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PgDir = "$env:LOCALAPPDATA\Programs\PostgreSQL\16"
$PgBin = "$PgDir\pgsql\bin"
$PgData = "$PgDir\data"
$PgLog = "$PgDir\postgres.log"

if (-not (Test-Path "$PgBin\pg_ctl.exe")) {
    throw "PostgreSQL 16 binaries not found at $PgBin"
}

& "$PgBin\pg_ctl.exe" -D $PgData status *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Starting PostgreSQL 16..."
    & "$PgBin\pg_ctl.exe" -D $PgData -l $PgLog start
} else {
    Write-Host "PostgreSQL 16 is already running."
}

Write-Host "Starting Quarry Management API on http://127.0.0.1:8000 ..."
Push-Location $Root
try {
    & "$Root\.venv\Scripts\uvicorn.exe" app.main:app --app-dir server --host 127.0.0.1 --port 8000 --env-file server/.env
} finally {
    Pop-Location
}
