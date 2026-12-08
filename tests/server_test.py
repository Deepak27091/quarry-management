"""End-to-end test of the self-hosted stack: FastAPI + PostgreSQL + the real index.html through adapter.js.
Needs a running API (see INSTALL.md) with the sample backup imported and the owner login.
    API_URL=http://localhost:8077 OWNER_PW=owner12345 python tests/server_test.py"""
import json, os, sys, urllib.request
from playwright.sync_api import sync_playwright
API = os.environ.get("API_URL", "http://localhost:8000"); PW = os.environ.get("OWNER_PW", "owner12345")
N = 0
def ok(c, label, extra=""):
    global N; N += 1
    if not c: raise AssertionError(f"FAILED: {label} {extra}")
def call(method, path, body=None, token=None, expect=200):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})})
    try:
        with urllib.request.urlopen(req) as r: code, data = r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e: code, data = e.code, json.loads(e.read() or b"{}")
    ok(code == expect, f"{method} {path} -> {code}", str(data)[:120]); return data

# ---- API rules ----
own = call("POST", "/api/login", {"username": "owner", "password": PW})["token"]
call("POST", "/api/login", {"username": "owner", "password": "wrong"}, expect=401)
fin = call("POST", "/api/users", {"name": "Finance Person", "username": "fin", "password": "finance123"}, own)
mgr = call("POST", "/api/users", {"name": "Site Manager", "username": "mgr", "password": "manager123"}, own)
call("PUT", f"/api/c/members/{fin['id']}", {"role": "finance", "perm": {}, "quarries": [], "active": True}, own)
call("PUT", f"/api/c/members/{mgr['id']}", {"role": "manager", "perm": {}, "quarries": ["main"], "active": True}, own)
ft = call("POST", "/api/login", {"username": "fin", "password": "finance123"})["token"]
mt = call("POST", "/api/login", {"username": "mgr", "password": "manager123"})["token"]
call("PUT", f"/api/c/members/{mgr['id']}", {"role": "admin"}, mt, expect=403)                  # manager can't change access
b = call("POST", "/api/c/blocks", {"date": "2026-11-20", "grade": "Boulder", "length": 100, "width": 100, "height": 100, "m3": 1, "price": 0, "quarryId": "main", "blockId": "WHATEVER", "status": "ok"}, mt)
ok(b["blockId"].startswith("B261120-") and b["createdBy"] == mgr["id"], "server gives the block number and createdBy", b["blockId"])
b2 = call("POST", "/api/c/blocks", {"date": "2026-11-20", "grade": "Boulder", "length": 100, "width": 100, "height": 100, "m3": 1, "price": 0, "quarryId": "main", "status": "ok"}, mt)
ok(int(b2["blockId"].split("-")[-1]) == int(b["blockId"].split("-")[-1]) + 1, "numbers run in order on the server")
call("PATCH", f"/api/c/blocks/{b['id']}", {"length": 999}, mt, expect=403)                    # measures frozen
call("DELETE", f"/api/c/blocks/{b['id']}", {}, mt, expect=403)                                 # nothing deleted
call("POST", "/api/c/blocks", {"date": "2026-11-20", "grade": "Boulder", "length": 1, "width": 1, "height": 1, "m3": 0, "quarryId": "other", "status": "ok"}, mt, expect=403)  # wrong quarry
cust = call("GET", "/api/c/customers", token=mt)[0]["id"]
s = call("POST", "/api/c/sales", {"date": "2026-11-20", "customerId": cust, "items": [{"blockId": b["id"], "code": b["blockId"], "grade": "Boulder", "m3": 1, "rate": 1000, "amount": 1000}], "subtotal": 1000, "vat": False, "vatAmt": 0, "total": 1000, "royaltyPct": 5, "royaltyAmt": 50, "truck": {"plate": "T-1"}, "status": "pending", "quarryId": "main"}, mt)
call("PATCH", f"/api/c/sales/{s['id']}", {"status": "approved"}, mt, expect=403)              # manager can't approve
a = call("PATCH", f"/api/c/sales/{s['id']}", {"status": "approved"}, ft); ok(a["status"] == "approved" and a["createdBy"] == mgr["id"], "finance approves the manager's loading")
e1 = call("POST", "/api/c/expenses", {"date": "2026-11-06", "type": "Food", "base": 50000, "total": 50000, "status": "pending", "quarryId": "main"}, ft)
call("PATCH", f"/api/c/expenses/{e1['id']}", {"status": "approved"}, ft, expect=403)          # finance can't approve own expense
call("PATCH", f"/api/c/expenses/{e1['id']}", {"status": "approved"}, own)
call("PUT", "/api/c/periods/main_2026-10", {"closed": True, "_q": "main", "_k": "2026-10"}, own)
call("POST", "/api/c/expenses", {"date": "2026-10-05", "type": "Fuel", "base": 10, "total": 10, "status": "approved", "quarryId": "main"}, mt, expect=403)  # closed month
call("POST", "/api/c/expenses", {"date": "2026-11-05", "type": "Fuel", "base": 10, "total": 10, "status": "approved", "quarryId": "main"}, mt)
ok(any(x["id"] == b["id"] for x in call("GET", "/api/c/blocks", token=ft)), "finance sees the block")
# access management: reset password, pause login, change own password
call("POST", f"/api/users/{mgr['id']}", {"password": "newpass999"}, own); call("POST", "/api/login", {"username": "mgr", "password": "manager123"}, expect=401)
mt = call("POST", "/api/login", {"username": "mgr", "password": "newpass999"})["token"]
call("POST", f"/api/users/{mgr['id']}", {"password": "x"}, mt, expect=403)                   # manager can't reset passwords
call("POST", f"/api/users/{mgr['id']}", {"active": False}, own); call("POST", "/api/login", {"username": "mgr", "password": "newpass999"}, expect=401)
call("GET", "/api/me", token=mt, expect=401)                                                  # paused login's token stops working
call("POST", f"/api/users/{mgr['id']}", {"active": True}, own); mt = call("POST", "/api/login", {"username": "mgr", "password": "newpass999"})["token"]
call("POST", "/api/password", {"old": "wrong", "new": "abcdefgh1"}, mt, expect=400)
call("POST", "/api/password", {"old": "newpass999", "new": "abcdefgh1"}, mt); call("POST", "/api/login", {"username": "mgr", "password": "abcdefgh1"})
ok(len(call("GET", "/api/users", token=own)) == 3, "logins listed")
# email documents: settings (secrets hidden), send through a local SMTP catcher
import threading, urllib.request as ur
from aiosmtpd.controller import Controller
class Sink:
    got = []
    async def handle_DATA(self, server, session, envelope): Sink.got.append(envelope); return "250 OK"
ctl = Controller(Sink(), hostname="127.0.0.1", port=8025); ctl.start()
call("PUT", "/api/email/settings", {"provider": "smtp", "fromEmail": "quarry@teja.test", "fromName": "TEJA", "to": "owner@teja.test, accounts@teja.test", "smtpHost": "127.0.0.1", "smtpPort": "8025", "smtpUser": "", "smtpPass": "secret"}, own)
call("PUT", "/api/email/settings", {"to": "x@y"}, mt, expect=403)                            # manager can't change email settings
es = call("GET", "/api/email/settings", token=mt); ok("smtpPass" not in es and es["smtpPassSet"] and es["to"].startswith("owner@"), "email settings readable, secret hidden")
boundary = "----teja"; pdf = b"%PDF-1.4 test"
body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"subject\"\r\n\r\nDelivery note D1\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"Delivery-D1.pdf\"\r\nContent-Type: application/pdf\r\n\r\n").encode() + pdf + f"\r\n--{boundary}--\r\n".encode()
req = ur.Request(API + "/api/email/send", data=body, method="POST", headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Authorization": "Bearer " + mt})
with ur.urlopen(req) as r: j = json.loads(r.read())
ok(j["ok"] and j["to"] == ["owner@teja.test", "accounts@teja.test"], "email sent to the configured addresses", str(j))
import email as _em; msg = _em.message_from_bytes(Sink.got[0].content); att = [pt for pt in msg.walk() if pt.get_content_type() == "application/pdf"]
ok(len(Sink.got) == 1 and Sink.got[0].rcpt_tos == ["owner@teja.test", "accounts@teja.test"] and msg["Subject"] == "Delivery note D1" and att and att[0].get_filename() == "Delivery-D1.pdf" and att[0].get_payload(decode=True) == pdf, "SMTP server received the PDF attachment")
ctl.stop(); N += 0
print(f"API: {N} checks passed")

# ---- browser through adapter.js ----
with sync_playwright() as p:
    br = p.chromium.launch(executable_path="/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None)
    ctx = br.new_context(viewport={"width": 390, "height": 844}); pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(API + "/"); pg.wait_for_selector("#tjlogin form")
    pg.fill("#tjlogin input[name=u]", "owner"); pg.fill("#tjlogin input[name=p]", PW); pg.click("#tjlogin button"); pg.wait_for_timeout(2500)
    ok(pg.evaluate("S.view") == "quarries" and not pg.evaluate("S.demo"), "logged in, live mode (not preview)")
    ok(pg.evaluate("S.raw.blocks.length") >= 12 and pg.evaluate("S.isOwner"), "data loaded from the server as owner")
    pg.evaluate("openQuarry('main');go('blockForm')"); pg.fill("#f_length", "120"); pg.fill("#f_width", "110"); pg.fill("#f_height", "100"); pg.click('[data-a="save-block"]'); pg.wait_for_timeout(1500)
    ok(pg.evaluate("S.data.blocks.some(b=>b.length===120&&b.width===110)"), "block saved through the API and shown")
    got = call("GET", "/api/c/blocks", token=own); ok(any(x.get("length") == 120 and x.get("width") == 110 for x in got), "block is in PostgreSQL")
    pg2 = ctx.new_page(); pg2.goto(API + "/"); pg2.wait_for_timeout(2500)
    n_before = pg2.evaluate("S.raw.blocks.length")
    call("POST", "/api/c/blocks", {"date": "2026-11-21", "grade": "Jackhammer", "length": 50, "width": 50, "height": 50, "m3": 0.125, "quarryId": "main", "status": "ok"}, own)
    pg2.wait_for_timeout(1500); ok(pg2.evaluate("S.raw.blocks.length") == n_before + 1, "second phone receives the live update")
    pg.evaluate("go('home')"); ok(pg.locator('[data-a="pwd"]').count() == 1 and pg.locator('[data-a="signout"]').count() == 1, "home shows change password and sign out")
    pg.evaluate("go('users')"); pg.wait_for_timeout(800)
    ok(pg.locator('[data-a="resetpw"]').count() >= 2 and pg.locator('[data-a="loginactive"]').count() >= 2, "users page lists logins with reset and pause")
    pg.locator('[data-a="resetpw"]').first.click(); pg.fill("#rp_new", "resetme123"); pg.click('[data-a="resetpwsave"]'); pg.wait_for_timeout(600)
    ok(pg.evaluate("S.toast").startswith("Password reset"), "password reset from the app", pg.evaluate("S.toast"))
    pg.evaluate("S.email={to:'owner@teja.test'};go('customer',{id:S.data.customers[0].id})"); pg.wait_for_timeout(300)
    pg.locator('[data-a="pdf"][data-k="statement"]').click(); pg.wait_for_timeout(200)
    ok(pg.locator('[data-a="pdfout"]').count() == 3 and "owner@teja.test" in pg.inner_text(".modal"), "Submit box offers download / email / both")
    pg.evaluate("S.modal=null;go('settings')"); pg.wait_for_timeout(800)
    ok(pg.locator("#emailForm").count() == 1 and pg.input_value("#emailForm [name=to]").startswith("owner@"), "email settings card on Settings")
    ok(not errs, "no browser errors", str(errs[:2])); br.close()
print(f"ALL OK: {N} checks passed")
