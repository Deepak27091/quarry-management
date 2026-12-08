# Quarry Management: self-hosted installation

The app runs as **one Python API (FastAPI) + PostgreSQL**, serving the same `app/index.html` as the hosted preview.
Rules are enforced on the server: logins, per-person permissions, maker-checker, closed months, unique numbers, nothing deleted.

```
phones / laptops  ──HTTPS──►  Nginx  ──►  API (uvicorn :8000)  ──►  PostgreSQL 16
                                              ├─ serves /          (the app)
                                              ├─ /api/...          (JSON)  ·  /api/ws (live updates)
                                              └─ /_blob/<id>       (photos, scans)
```

## 1. Server

| | Minimum | Recommended |
|---|---|---|
| Machine | 2 vCPU, 4 GB RAM, 40 GB SSD | 4 vCPU, 8 GB RAM, 80 GB NVMe |
| OS | Ubuntu 22.04 / 24.04 LTS | same |
| Cost | ≈ €5–10 / month (Hetzner CX22, DigitalOcean basic) | ≈ €10–25 / month |

A cloud VPS beats a computer at the quarry office: stable power, fixed address, snapshots. Open ports 22, 80, 443 only.

## 2. Install (Docker, about 15 minutes)

```bash
# on the server, as root
apt update && apt install -y docker.io docker-compose-v2 nginx certbot python3-certbot-nginx git
git clone <your repo or copy the folder>  /opt/teja && cd /opt/teja
cp server/.env.example server/.env
nano server/.env        # set DATABASE_URL password, SECRET_KEY (long random), OWNER_PASSWORD
echo "DB_PASSWORD=<same password as in DATABASE_URL>" > .env
docker compose up -d --build
docker compose logs api | grep "owner login"      # first start prints the owner login
```

Nginx and HTTPS (replace the domain; point its DNS A record at the server first):

```bash
cp server/nginx.conf /etc/nginx/sites-available/teja
sed -i 's/quarry.example.com/quarry.yourcompany.com/' /etc/nginx/sites-available/teja
ln -s /etc/nginx/sites-available/teja /etc/nginx/sites-enabled/ && nginx -t && systemctl reload nginx
certbot --nginx -d quarry.yourcompany.com
```

Open `https://quarry.yourcompany.com`, sign in as the owner, change the password (`POST /api/password` is also exposed; the app's Settings will get a button).

## 3. Bring in the existing data

In the hosted preview: Admin → Backup & data → **Download full backup**. Copy the JSON to the server, then:

```bash
docker compose cp Quarry-backup-2026-11-05.json api:/tmp/b.json
docker compose exec api python server/import_backup.py /tmp/b.json
```

Photos stored in the hosted preview are not in the backup file (only their ids). Records keep their photo ids; re-upload important scans (licence) from the app.

## 4. Users

1. Users & access → **Create a login**: name, username, password. Give the person the username and password.
2. Search the name → set role, quarries and ticks → Save access.
3. Pausing someone: untick "Access active". Password reset: `POST /api/users/<id>` with `{"password":"..."}` as Owner/Admin (a button follows).

## 5. Backups

- `backup` container writes `backups/teja-YYYY-MM-DD.dump` daily and keeps 30 days. Copy that folder off the server (rclone to Google Drive: `rclone copy /opt/teja/backups gdrive:QuarryBackup`).
- Restore: `docker compose exec -T db pg_restore -U teja -d teja --clean < backups/teja-2026-11-05.dump`
- Photos and PDFs live inside the database (`files` table), so one dump holds everything.
- Also take a VPS snapshot weekly.

## 6. Updates

```bash
cd /opt/teja && git pull && docker compose up -d --build
```
The schema file is applied on every start (`CREATE ... IF NOT EXISTS`), so updates need no manual migration.

## 7. Without Docker (plain Ubuntu)

```bash
apt install -y python3.12-venv postgresql-16
sudo -u postgres psql -c "CREATE USER teja PASSWORD 'secret';" -c "CREATE DATABASE teja OWNER teja;"
cd /opt/teja && python3 -m venv .venv && .venv/bin/pip install -r server/requirements.txt
cd server && DATABASE_URL=postgresql://teja:secret@localhost/teja SECRET_KEY=... OWNER_PASSWORD=... \
  ../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Put that command in a systemd service (`Restart=always`) and use the same Nginx config.

## 8. Checks

- `curl https://quarry.yourcompany.com/api/health` → `{"ok":true,...}`
- API docs: `/api/docs`
- Full test against a running server: `API_URL=https://... OWNER_PW=... python tests/server_test.py` (37 checks: rules, numbering, closed months, live updates).

## 9. What the server enforces (even if a phone is tampered with)

| Rule | Where |
|---|---|
| Login, 30-day token, bcrypt passwords | `main.py` |
| Role + tick grid per person, quarry access | `rules.can`, `rules.quarry_allowed` |
| Approve / pass / pay / reject only Owner or Finance, never your own entry | `rules.check_write` |
| No delete; measures and amounts of saved entries frozen | `rules.check_write` |
| Closed months | `rules.check_write` + `periods` docs |
| Block / truck / adjustment numbers given by the server, unique per quarry | `write()` + unique indexes |
| Every write recorded with before/after in `changes` | `write()` |
