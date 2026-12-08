#!/bin/sh
# local test helper: fresh database + API on port 8077 with the sample data (needs PostgreSQL on port 5499, see server_test.py)
pkill -f "uvicorn app.main" 2>/dev/null; sleep 1
psql -h /tmp -p 5499 -U postgres -qc "DROP DATABASE IF EXISTS teja" && psql -h /tmp -p 5499 -U postgres -qc "CREATE DATABASE teja OWNER teja"
cd "$(dirname "$0")/../server" && (DATABASE_URL=postgresql://teja:teja@localhost:5499/teja OWNER_PASSWORD=owner12345 SECRET_KEY=test nohup python3 -m uvicorn app.main:app --port 8077 > "${1:-/tmp}/api.log" 2>&1 &)
sleep 4 && cd .. && DATABASE_URL=postgresql://teja:teja@localhost:5499/teja python3 server/import_backup.py sample-data/sample-backup.json
