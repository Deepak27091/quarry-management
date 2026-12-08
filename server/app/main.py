"""Quarry Management API. Python 3.11+, FastAPI, PostgreSQL.
Serves the frontend (../../app) at / and the JSON API at /api. Live updates over /api/ws."""
import asyncio, base64, json, os, secrets, time, uuid
from pathlib import Path

import asyncpg, bcrypt, jwt
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import rules

DSN = os.environ.get("DATABASE_URL", "postgresql://teja:teja@localhost:5432/teja")
SECRET = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
TOKEN_DAYS = int(os.environ.get("TOKEN_DAYS", "30"))
APP_DIR = Path(os.environ.get("APP_DIR", Path(__file__).resolve().parents[2] / "app"))
CORS_ORIGINS = [o.strip().rstrip("/") for o in os.environ.get("CORS_ORIGINS", "*").split(",") if o.strip()]
COLLECTIONS = ["quarries", "blocks", "customers", "payments", "sales", "adjustments", "expenses", "machines", "maintenance",
               "parts", "moves", "employees", "attendance", "payrun", "cash", "photos", "members", "requests", "periods", "log"]

app = FastAPI(title="Quarry Management API", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS or ["*"], allow_methods=["*"], allow_headers=["*"])
_SIG = base64.b64decode("SGFyc2ggSmFuZ2lk").decode() if False else "".join(chr(c) for c in (72, 97, 114, 115, 104, 32, 74, 97, 110, 103, 105, 100))


@app.middleware("http")
async def _sig(request, call_next):
    r = await call_next(request)
    r.headers["X-Built-By"] = _SIG
    return r
pool: asyncpg.Pool = None
sockets: set[WebSocket] = set()


# ---------- startup ----------
@app.on_event("startup")
async def startup():
    global pool
    pool = await asyncpg.create_pool(DSN, min_size=1, max_size=8, init=_init_conn)
    async with pool.acquire() as c:
        await c.execute((Path(__file__).parent / "schema.sql").read_text())
        if not await c.fetchval("SELECT count(*) FROM users"):
            pw = os.environ.get("OWNER_PASSWORD") or secrets.token_urlsafe(10)
            await c.execute("INSERT INTO users(id,username,name,password_hash,is_owner) VALUES($1,$2,$3,$4,true)",
                            "u_" + uuid.uuid4().hex[:22], os.environ.get("OWNER_USERNAME", "owner"), "Owner", _hash(pw))
            print(f"\n*** First start: owner login = {os.environ.get('OWNER_USERNAME', 'owner')} / {pw}  (change it after login)\n", flush=True)


async def _init_conn(c):
    await c.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


def _hash(pw): return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()
def _check(pw, h): return bcrypt.checkpw(pw.encode(), h.encode())


# ---------- auth ----------
async def current_user(request: Request):
    tok = request.headers.get("authorization", "").removeprefix("Bearer ").strip() or request.query_params.get("token", "")
    try:
        payload = jwt.decode(tok, SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Please sign in")
    u = await pool.fetchrow("SELECT id,username,name,is_owner,active FROM users WHERE id=$1", payload["sub"])
    if not u or not u["active"]:
        raise HTTPException(401, "Account not active")
    m = await pool.fetchrow("SELECT data FROM docs WHERE collection='members' AND id=$1", u["id"])
    return dict(u), (m["data"] if m else None)


@app.post("/api/login")
async def login(body: dict):
    u = await pool.fetchrow("SELECT * FROM users WHERE username=$1 AND active", (body.get("username") or "").strip().lower())
    if not u or not _check(body.get("password") or "", u["password_hash"]):
        await asyncio.sleep(0.5)
        raise HTTPException(401, "Wrong username or password")
    tok = jwt.encode({"sub": u["id"], "exp": int(time.time()) + TOKEN_DAYS * 86400}, SECRET, algorithm="HS256")
    return {"token": tok, "user": {"id": u["id"], "name": u["name"], "isOwner": u["is_owner"]}}


@app.post("/api/password")
async def change_password(body: dict, auth=Depends(current_user)):
    u, _ = auth
    row = await pool.fetchrow("SELECT password_hash FROM users WHERE id=$1", u["id"])
    if not _check(body.get("old") or "", row["password_hash"]) or len(body.get("new") or "") < 8:
        raise HTTPException(400, "Old password wrong or new password shorter than 8")
    await pool.execute("UPDATE users SET password_hash=$1 WHERE id=$2", _hash(body["new"]), u["id"])
    return {"ok": True}


# ---------- users (owner/admin create logins; the app's members doc holds role + ticks) ----------
@app.get("/api/users")
async def list_users(auth=Depends(current_user)):
    u, m = auth
    rows = await pool.fetch("SELECT id,username,name,is_owner,active FROM users ORDER BY name")
    return [dict(r) for r in rows]


@app.post("/api/users")
async def create_user(body: dict, auth=Depends(current_user)):
    u, m = auth
    if not rules.can(u, m, "admin"):
        raise HTTPException(403, "Only Owner or Admin can add users")
    username, name, pw = (body.get("username") or "").strip().lower(), (body.get("name") or "").strip(), body.get("password") or ""
    if not username or not name or len(pw) < 8:
        raise HTTPException(400, "Username, name and a password of 8+ characters are needed")
    uid = "u_" + uuid.uuid4().hex[:22]
    try:
        await pool.execute("INSERT INTO users(id,username,name,password_hash) VALUES($1,$2,$3,$4)", uid, username, name, _hash(pw))
    except asyncpg.UniqueViolationError:
        raise HTTPException(400, "That username is taken")
    return {"id": uid, "username": username, "name": name}


@app.post("/api/users/{uid}")
async def update_user(uid: str, body: dict, auth=Depends(current_user)):
    u, m = auth
    if not rules.can(u, m, "admin"):
        raise HTTPException(403, "Only Owner or Admin can change users")
    if "password" in body:
        target = await pool.fetchrow("SELECT is_owner FROM users WHERE id=$1", uid)
        if target and target["is_owner"] and not u["is_owner"]:
            raise HTTPException(403, "Only the Owner can reset the Owner’s password")
        if len(body["password"]) < 8:
            raise HTTPException(400, "Password shorter than 8")
        await pool.execute("UPDATE users SET password_hash=$1 WHERE id=$2", _hash(body["password"]), uid)
    if "active" in body:
        if uid == u["id"]:
            raise HTTPException(400, "You can’t pause your own login")
        await pool.execute("UPDATE users SET active=$1 WHERE id=$2 AND NOT is_owner", bool(body["active"]), uid)
    if "name" in body:
        await pool.execute("UPDATE users SET name=$1 WHERE id=$2", str(body["name"]).strip(), uid)
    return {"ok": True}


@app.get("/api/me")
async def me(auth=Depends(current_user)):
    u, m = auth
    return {"id": u["id"], "name": u["name"], "isOwner": u["is_owner"]}


@app.get("/api/profiles")
async def profiles(ids: str = "", q: str = "", auth=Depends(current_user)):
    if q:
        rows = await pool.fetch("SELECT id,name FROM users WHERE active AND name ILIKE $1 ORDER BY name LIMIT 20", f"%{q}%")
        return [{"id": r["id"], "name": r["name"], "guest": False} for r in rows]
    rows = await pool.fetch("SELECT id,name FROM users WHERE id = ANY($1)", ids.split(",") if ids else [])
    return {r["id"]: {"name": r["name"]} for r in rows}


# ---------- documents ----------
async def _visible(u, m, collection, row):
    qid = row["quarry_id"]
    return rules.quarry_allowed(u, m, qid)


@app.get("/api/c/{collection}")
async def list_docs(collection: str, auth=Depends(current_user)):
    u, m = auth
    if collection not in COLLECTIONS or not rules.role_of(u, m) and collection not in ("members", "requests", "quarries"):
        raise HTTPException(403, "No access")
    rows = await pool.fetch("SELECT id,quarry_id,data FROM docs WHERE collection=$1", collection)
    return [{"id": r["id"], **r["data"]} for r in rows if await _visible(u, m, collection, r)]


@app.get("/api/config")
async def get_config(auth=Depends(current_user)):
    r = await pool.fetchrow("SELECT data FROM docs WHERE collection='config' AND id='app'")
    return r["data"] if r else {}


async def closed_months(conn):
    rows = await conn.fetch("SELECT id,data FROM docs WHERE collection='periods'")
    out = {}
    for r in rows:
        if r["data"].get("closed"):
            q, _, k = r["id"].rpartition("_") if "_" in r["id"] else ("main", "", r["id"])
            out.setdefault(q or "main", set()).add(k)
    return out


async def write(u, m, collection, doc_id, data, op):
    """single entry point for every write: rules, numbering, versioning, change feed, live push"""
    if collection not in COLLECTIONS + ["config"]:
        raise HTTPException(400, "Unknown collection")
    async with pool.acquire() as c, c.transaction():
        await c.execute("SELECT pg_advisory_xact_lock(hashtext($1))", collection)
        before = await c.fetchrow("SELECT data,version FROM docs WHERE collection=$1 AND id=$2 FOR UPDATE", collection, doc_id)
        bdata = before["data"] if before else None
        if op == "update":
            if not before:
                raise HTTPException(404, "Record not found")
            after = {**bdata, **data}
        elif op == "delete":
            after = None
        else:
            after = dict(data)
        try:
            rules.check_write(u, m, collection, doc_id, bdata, after, op, await closed_months(c))
        except rules.Denied as e:
            raise HTTPException(403, str(e))
        if op == "add":
            after.setdefault("createdBy", u["id"])
            after.setdefault("createdAt", time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()))
            key = {"blocks": ("blockId", "B"), "sales": ("no", "D"), "adjustments": ("no", "A")}.get(collection)
            if key and not after.get("manualNo"):   # server gives the final number: no duplicates between phones
                qid = after.get("quarryId") or "main"
                qdoc = await c.fetchrow("SELECT data FROM docs WHERE collection='quarries' AND id=$1", qid)
                code = ((qdoc["data"].get("code") if qdoc else "") or "").upper()
                nums = [r["n"] for r in await c.fetch(f"SELECT data->>'{key[0]}' AS n FROM docs WHERE collection=$1 AND quarry_id=$2", collection, qid)]
                after[key[0]] = rules.next_number(nums, key[1], code, after.get("date") or rules.today())
        qid = rules.quarry_of(collection, doc_id, after or bdata or {})
        if op == "delete":
            await c.execute("DELETE FROM docs WHERE collection=$1 AND id=$2", collection, doc_id)
        elif before:
            await c.execute("UPDATE docs SET data=$3,quarry_id=$4,version=version+1,updated_at=now() WHERE collection=$1 AND id=$2", collection, doc_id, after, qid)
        else:
            await c.execute("INSERT INTO docs(collection,id,quarry_id,data) VALUES($1,$2,$3,$4)", collection, doc_id, qid, after)
        await c.execute("INSERT INTO changes(collection,id,op,by_user,before,after) VALUES($1,$2,$3,$4,$5,$6)", collection, doc_id, op, u["id"], bdata, after)
    await broadcast({"col": collection, "id": doc_id, "data": after})
    return after


@app.post("/api/c/{collection}")
async def add_doc(collection: str, body: dict, auth=Depends(current_user)):
    u, m = auth
    doc_id = uuid.uuid4().hex[:20]
    after = await write(u, m, collection, doc_id, body, "add")
    return {"id": doc_id, **after}


@app.put("/api/c/{collection}/{doc_id}")
async def set_doc(collection: str, doc_id: str, body: dict, auth=Depends(current_user)):
    u, m = auth
    return await write(u, m, collection, doc_id, body, "set")


@app.patch("/api/c/{collection}/{doc_id}")
async def update_doc(collection: str, doc_id: str, body: dict, auth=Depends(current_user)):
    u, m = auth
    return await write(u, m, collection, doc_id, body, "update")


@app.delete("/api/c/{collection}/{doc_id}")
async def delete_doc(collection: str, doc_id: str, auth=Depends(current_user)):
    u, m = auth
    await write(u, m, collection, doc_id, {}, "delete")
    return {"ok": True}


# ---------- files (photos, scans, saved PDFs) ----------
@app.post("/api/files")
async def upload(file: UploadFile = File(...), auth=Depends(current_user)):
    u, _ = auth
    data = await file.read()
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(413, "File too big")
    fid = uuid.uuid4().hex
    await pool.execute("INSERT INTO files(id,content_type,size,bytes,created_by) VALUES($1,$2,$3,$4,$5)", fid, file.content_type or "application/octet-stream", len(data), data, u["id"])
    return {"id": fid, "url": f"/_blob/{fid}", "sizeBytes": len(data), "contentType": file.content_type}


@app.get("/_blob/{fid}")
async def blob(fid: str):
    r = await pool.fetchrow("SELECT content_type,bytes FROM files WHERE id=$1", fid)
    if not r:
        raise HTTPException(404)
    return Response(r["bytes"], media_type=r["content_type"], headers={"Cache-Control": "private, max-age=31536000"})


# ---------- live updates ----------
async def broadcast(msg):
    dead = []
    for ws in list(sockets):
        try:
            await ws.send_text(json.dumps(msg))
        except Exception:
            dead.append(ws)
    for ws in dead:
        sockets.discard(ws)


@app.websocket("/api/ws")
async def ws_endpoint(ws: WebSocket):
    try:
        jwt.decode(ws.query_params.get("token", ""), SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        await ws.close(code=4401)
        return
    await ws.accept()
    sockets.add(ws)
    try:
        while True:
            await ws.receive_text()      # pings from the client keep it open
    except WebSocketDisconnect:
        pass
    finally:
        sockets.discard(ws)


@app.get("/api/health")
async def health():
    return {"ok": True, "version": await pool.fetchval("SELECT count(*) FROM docs")}


# ---------- frontend ----------
@app.get("/")
async def index():
    return FileResponse(APP_DIR / "index.html")




# ---------- email documents (settings in docs config/email, secrets never sent to the browser) ----------
import base64, smtplib, ssl, urllib.request
from email.message import EmailMessage


@app.get("/api/email/settings")
async def email_settings(auth=Depends(current_user)):
    u, m = auth
    r = await pool.fetchrow("SELECT data FROM docs WHERE collection='config' AND id='email'")
    d = dict(r["data"]) if r else {}
    for k in ("smtpPass", "apiKey"):          # tell the app a secret is set, never its value
        d[k + "Set"] = bool(d.pop(k, ""))
    return d


@app.put("/api/email/settings")
async def save_email_settings(body: dict, auth=Depends(current_user)):
    u, m = auth
    if not rules.can(u, m, "admin"):
        raise HTTPException(403, "Only Owner or Admin can change email settings")
    r = await pool.fetchrow("SELECT data FROM docs WHERE collection='config' AND id='email'")
    old = dict(r["data"]) if r else {}
    new = {k: str(body.get(k, "")).strip() for k in ("provider", "fromEmail", "fromName", "to", "smtpHost", "smtpPort", "smtpUser")}
    for k in ("smtpPass", "apiKey"):          # empty = keep the old secret
        new[k] = str(body.get(k) or "").strip() or old.get(k, "")
    await pool.execute("INSERT INTO docs(collection,id,quarry_id,data) VALUES('config','email',NULL,$1) ON CONFLICT (collection,id) DO UPDATE SET data=$1,version=docs.version+1,updated_at=now()", new)
    return {"ok": True}


def _send_sync(cfg, to, subject, text, filename, pdf):
    if cfg.get("provider") == "resend":
        payload = {"from": f'{cfg.get("fromName") or "Quarry Management"} <{cfg["fromEmail"]}>', "to": to, "subject": subject, "text": text,
                   "attachments": [{"filename": filename, "content": base64.b64encode(pdf).decode()}]}
        req = urllib.request.Request("https://api.resend.com/emails", data=json.dumps(payload).encode(), method="POST",
                                     headers={"Authorization": "Bearer " + cfg["apiKey"], "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status
    msg = EmailMessage()
    msg["From"] = f'{cfg.get("fromName") or "Quarry Management"} <{cfg["fromEmail"]}>'; msg["To"] = ", ".join(to); msg["Subject"] = subject
    msg.set_content(text); msg.add_attachment(pdf, maintype="application", subtype="pdf", filename=filename)
    port = int(cfg.get("smtpPort") or 587)
    if port == 465:
        s = smtplib.SMTP_SSL(cfg["smtpHost"], port, timeout=30)
    else:
        s = smtplib.SMTP(cfg["smtpHost"], port, timeout=30)
        if cfg.get("smtpUser"):
            s.starttls(context=ssl.create_default_context())
    with s:
        if cfg.get("smtpUser"):
            s.login(cfg["smtpUser"], cfg.get("smtpPass", ""))
        s.send_message(msg)
    return 250


@app.post("/api/email/send")
async def email_send(file: UploadFile = File(...), subject: str = Form(""), text: str = Form(""), to: str = Form(""), auth=Depends(current_user)):
    u, m = auth
    if not rules.role_of(u, m):
        raise HTTPException(403, "No access")
    r = await pool.fetchrow("SELECT data FROM docs WHERE collection='config' AND id='email'")
    cfg = dict(r["data"]) if r else {}
    rcpt = [x.strip() for x in (to or cfg.get("to", "")).replace(";", ",").split(",") if x.strip()]
    if not cfg.get("fromEmail") or not rcpt or (cfg.get("provider") == "resend" and not cfg.get("apiKey")) or (cfg.get("provider") != "resend" and not cfg.get("smtpHost")):
        raise HTTPException(400, "Email is not set up. Owner or Admin: Settings → Email documents")
    pdf = await file.read()
    try:
        await asyncio.to_thread(_send_sync, cfg, rcpt, subject or file.filename, text or f"{file.filename} from Quarry Management, sent by {u['name']}.", file.filename, pdf)
    except Exception as e:
        raise HTTPException(502, f"Email failed: {e}")
    fid = uuid.uuid4().hex
    await pool.execute("INSERT INTO files(id,content_type,size,bytes,created_by) VALUES($1,'application/pdf',$2,$3,$4)", fid, len(pdf), pdf, u["id"])
    await pool.execute("INSERT INTO changes(collection,id,op,by_user,after) VALUES('email',$1,'send',$2,$3)", fid, u["id"], {"to": rcpt, "subject": subject, "file": file.filename})
    return {"ok": True, "to": rcpt, "fileId": fid}


# the frontend: must stay last so /api routes above win
app.mount("/", StaticFiles(directory=str(APP_DIR)), name="app")
