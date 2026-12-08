"""
Smoke + logic test for the TEJA Quarry app (app/index.html), version 2.

Runs the app in a headless browser in PREVIEW mode (no hosted runtime, data in memory),
loads the sample data, and checks every flow with exact numbers:
quarries, numbering, truck loading, approvals with maker-checker, block adjustments
(sold and yard, stale check, ledger effect), refunds, stock count, no-cancel rule,
inactive master data, attendance lock, per-quarry settings, quarry access, data check,
dashboard, every view for every role, every PDF and the all-in-one Excel file.

Setup (once):
    pip install playwright && python -m playwright install chromium
    npm install            # optional: local copies of jsPDF / autotable / SheetJS for offline runs
Run:
    python tests/smoke_test.py
"""
import json, os, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / "app" / "index.html").as_uri()
SAMPLE = json.loads((ROOT / "sample-data" / "sample-backup.json").read_text())
OUT = ROOT / "tests" / "out"
OUT.mkdir(exist_ok=True)
LOCAL_LIBS = {
    "**/jspdf.umd.min.js": ROOT / "node_modules/jspdf/dist/jspdf.umd.min.js",
    "**/jspdf.plugin.autotable.min.js": ROOT / "node_modules/jspdf-autotable/dist/jspdf.plugin.autotable.min.js",
    "**/xlsx.full.min.js": ROOT / "node_modules/xlsx/dist/xlsx.full.min.js",
}
CHECKS = []

def ok(cond, label, extra=""):
    CHECKS.append(label)
    if not cond:
        raise AssertionError(f"FAILED: {label} {extra}")

def main():
    errors = []
    with sync_playwright() as p:
        exe = os.environ.get("CHROMIUM_PATH") or ("/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None)
        b = p.chromium.launch(**({"executable_path": exe} if exe else {}))
        pg = b.new_page(viewport={"width": 390, "height": 844})
        pg.set_default_timeout(4000)
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: m.type == "error" and errors.append(m.text))
        for pat, fp in LOCAL_LIBS.items():
            if fp.exists():
                pg.route(pat, lambda r, req, fp=fp: r.fulfill(path=str(fp), content_type="application/javascript"))
        pg.goto(APP); pg.wait_for_timeout(400)
        E = pg.evaluate
        def toast(): return E("S.toast")
        def click(sel): pg.click(sel); pg.wait_for_timeout(60)

        E("""(b)=>{Object.keys(b.data).forEach(c=>{if(S.raw[c])S.raw[c]=b.data[c]});S.company={...S.company,...(b.settings||{})};
            S.downloads={save:async o=>{(window.__files=window.__files||[]).push({f:o.filename,d:Array.from(o.data instanceof Uint8Array?o.data:new TextEncoder().encode(o.data))})}};
            rescope();bump();render()}""", SAMPLE)
        ok(E("S.view") == "quarries", "starts on the quarries home")
        ok(pg.locator(".menubtn").is_visible() and not pg.locator("#side").is_visible(), "phone: menu button shown, drawer closed")
        ok(pg.locator(".top > :first-child").get_attribute("class") == "iconbtn menubtn", "phone: menu button is first, left of the title")
        click(".menubtn"); pg.wait_for_timeout(250)
        ok(pg.locator("#side").is_visible() and E("S.menu"), "phone: drawer opens")
        pg.locator('#side [data-a="go"][data-v="dash"]').click(); pg.wait_for_timeout(250)
        ok(E("S.view") == "dash" and not E("S.menu"), "phone: menu item navigates and closes the drawer")
        click(".menubtn"); pg.keyboard.press("Escape"); pg.wait_for_timeout(250)
        ok(not E("S.menu"), "phone: Escape closes the drawer")
        E("go('quarries')")

        # ---------- quarries ----------
        E("go('quarryForm')"); pg.fill("#f_name", "Test Quarry 2"); pg.fill("#f_code", "tq2")
        pg.fill("#f_licName", "Mining licence"); pg.fill("#f_licence", "ML/TEST/1"); pg.fill("#f_licIssue", "2026-01-01"); pg.fill("#f_licExpiry", "2025-01-01"); click('[data-a="save-quarry"]')
        ok("before its issue" in toast(), "licence expiry before issue refused", toast())
        pg.fill("#f_licExpiry", E("addDays(today(),10)")); click('[data-a="save-quarry"]')
        q2 = E("S.q"); ok(q2 != "main" and E("qCode()") == "TQ2", "new quarry added and opened")
        ok(E("licOf().number") == "ML/TEST/1" and E("licState(licOf())") == "soon", "licence saved on the quarry, expiring soon")
        E("go('royalty')"); ok("ML/TEST/1" in pg.inner_text(".main") and "Expires soon" in pg.inner_text(".main"), "licence shown on Royalty & licence")
        E("go('dash')"); ok("Mining licence expires" in pg.inner_text(".main"), "dashboard warns about licence expiry")
        E("go('quarryForm')"); pg.fill("#f_name", "No code"); click('[data-a="save-quarry"]')
        ok("short code" in toast(), "new quarry needs a code", toast())
        pg.fill("#f_name", "Another"); pg.fill("#f_code", "TQ2"); click('[data-a="save-quarry"]')
        ok("already used" in toast(), "duplicate quarry code refused", toast())
        E("go('home',{},true)")
        E("go('settings')"); pg.fill("#f_price_Jackhammer", "5000"); click('[data-a="save-settings"]')
        E("go('blockForm')"); pg.fill("#f_length", "200"); pg.fill("#f_width", "100"); pg.fill("#f_height", "100")
        ok(pg.input_value("#f_price") == "10000", "per-quarry price list used", pg.input_value("#f_price"))
        click('[data-a="save-block"]')
        ok(E("S.data.blocks.length") == 1 and E("S.data.blocks[0].blockId").startswith("TQ2-B"), "block number has quarry code", E("S.data.blocks[0].blockId"))
        ok(E("S.data.blocks[0].quarryId") == q2, "block stored with quarryId")
        E("openQuarry('main',true);go('home')")
        ok(E("S.data.blocks.every(b=>(b.quarryId||'main')==='main')"), "quarry data kept apart")
        ok(E("S.settings.priceJackhammer") == 4000, "main quarry keeps its own price")
        ok(E("licOf().number") == "ML/OR/0457/2023" and E("licState(licOf())") == "valid", "main quarry has its own licence")

        # ---------- block + advance ----------
        E("go('blockForm')")
        ok(pg.input_value("#f_blockId") == E("nextNo('blocks','B',today())"), "block number pre-filled on the form", pg.input_value("#f_blockId"))
        pg.fill("#f_date", E("addDays(today(),-1)")); pg.wait_for_timeout(50)
        ok(pg.input_value("#f_blockId") == E("nextNo('blocks','B',addDays(today(),-1))"), "block number follows the date")
        pg.fill("#f_date", E("today()"))
        used = E("live('blocks')[0].blockId")
        pg.fill("#f_blockId", used); pg.fill("#f_length", "100"); pg.fill("#f_width", "100"); pg.fill("#f_height", "100"); click('[data-a="save-block"]')
        ok("already used" in toast(), "duplicate typed block number refused", toast())
        pg.fill("#f_blockId", "paint-77"); click('[data-a="save-block"]')
        ok(E("S.data.blocks.some(b=>b.blockId==='PAINT-77'&&b.manualNo)"), "typed block number saved in upper case and flagged")
        E("S.dirty=false;go('blockForm')"); pg.fill("#f_length", "300"); pg.fill("#f_width", "180"); pg.fill("#f_height", "95")
        ok(pg.input_value("#f_ratePerM3") == "4000" and pg.input_value("#f_price") == "20520", "block: price per m3 from list, value = rate x m3", pg.input_value("#f_price"))
        pg.fill("#f_ratePerM3", "4500"); ok(pg.input_value("#f_price") == "23085", "block value follows a typed rate", pg.input_value("#f_price"))
        click('[data-a="save-block"]')
        ok(E("S.data.blocks.find(b=>b.price===23085).ratePerM3") == 4500, "rate per m3 stored on the block")

        # ---------- daily stock: several blocks in one go ----------
        n0 = E("S.data.blocks.length"); first = E("nextNo('blocks','B',today())")
        E("go('blocksBatch')")
        for i, (l, w, hh) in enumerate([(200, 100, 100), (150, 120, 80), (300, 150, 90)]):
            pg.fill(f"input[name=l{i}]", str(l)); pg.fill(f"input[name=w{i}]", str(w)); pg.fill(f"input[name=h{i}]", str(hh))
        pg.select_option("select[name=g1]", "Boulder")
        ok(pg.text_content("#bbN") == "3" and pg.text_content("#bm1") == "1.440", "batch rows show m3 live", pg.text_content("#bm1"))
        pg.fill("input[name=l3]", "100"); click('[data-a="save-blocks"]')
        ok("needs length" in toast(), "batch refuses a half-filled row", toast())
        pg.fill("input[name=l3]", ""); click('[data-a="save-blocks"]')
        ok(E("S.data.blocks.length") == n0 + 3 and E("S.view") == "blocks", "three blocks saved from the daily entry")
        ok(E(f"S.data.blocks.some(b=>b.blockId==='{first}'&&b.m3===2)") and E("S.data.blocks.some(b=>b.grade==='Boulder'&&b.m3===1.44&&b.ratePerM3===gPrice('Boulder'))"), "batch numbers in order, type and price list applied")
        nb = E("(()=>{const d=today();S.raw.blocks.push({id:'gap',blockId:'B'+d.slice(2).replace(/-/g,'')+'-07',date:d,status:'ok',m3:1,grade:'Boulder',length:100,width:100,height:100});changed();return nextNo('blocks','B',d)})()")
        ok(nb.endswith("-08"), "numbering is max + 1", nb)
        E("S.raw.blocks=S.raw.blocks.filter(b=>b.id!=='gap');changed()")
        cid = E("S.data.customers[0].id")
        E(f"go('paymentForm',{{customerId:'{cid}'}})")
        pg.fill("#f_m3", "10"); pg.fill("#f_rate", "3800"); pg.check("input[name=wht]"); pg.fill("#f_ref", "TT-1"); pg.fill("#f_whtCert", "W-1")
        ok(pg.text_content("#pNet") == "42,560.00", "advance: 38000 + VAT - 3% WHT", pg.text_content("#pNet"))
        click('[data-a="save-payment"]')

        # ---------- truck loading + maker-checker ----------
        E(f"go('saleForm',{{customerId:'{cid}'}})")
        pg.locator("input[type=checkbox][name^=b_]").first.check()
        click('[data-a="save-sale"]'); ok("plate" in toast(), "truck loading needs the plate", toast())
        tot = E("saleCalc(document.querySelector('#saleForm')).total")
        ok(pg.input_value("input[name=payBank]") == E(f"String({tot})") and pg.input_value("input[name=payCash]") == "", "bank / cash split defaults to all bank")
        pg.fill("input[name=payCash]", "5000"); pg.wait_for_timeout(50)
        ok(abs(float(pg.input_value("input[name=payBank]")) - (tot - 5000)) < 0.01, "typing cash fills bank = total - cash", pg.input_value("input[name=payBank]"))
        pg.fill("#f_plate", "3-AA-99999"); click('[data-a="save-sale"]')   # driver and the rest are optional
        ok(E("S.data.sales.find(s=>s.truck&&s.truck.plate==='3-AA-99999').payCash") == 5000 and abs(E("S.data.sales.find(s=>s.truck&&s.truck.plate==='3-AA-99999').payBank") - (tot - 5000)) < 0.01, "bank / cash split stored on the loading")
        sid = E("S.data.sales.find(s=>s.truck&&s.truck.plate==='3-AA-99999').id")
        ok(E(f"S.data.sales.find(s=>s.id==='{sid}').status") == "pending", "loading waits for approval")
        E("S.viewAs='finance'"); E(f"S.modal={{col:'sales',id:'{sid}'}};render()"); click('[data-a="approvesale"]')
        ok("Another approver" in toast() and E(f"S.data.sales.find(s=>s.id==='{sid}').status") == "pending", "finance can't approve own loading", toast())
        E("S.viewAs=null"); E(f"S.modal={{col:'sales',id:'{sid}'}};render()"); click('[data-a="approvesale"]')
        ok(E(f"S.data.sales.find(s=>s.id==='{sid}').status") == "approved", "owner approves loading")
        dup = E(f"(()=>{{const s=S.raw.sales.find(x=>x.id==='{sid}');const c=JSON.parse(JSON.stringify(s));c.id='dup';c.no='DUP';c.status='pending';c.createdBy='other';S.raw.sales.push(c);changed();return 1}})()")
        E("S.modal={col:'sales',id:'dup'};render()"); click('[data-a="approvesale"]')
        ok(E("S.data.sales.find(s=>s.id==='dup').status") == "pending", "block can't be sold twice")
        E("S.raw.sales=S.raw.sales.filter(s=>s.id!=='dup');S.modal=null;changed();render()")

        # ---------- block adjustment on a sold block ----------
        bid = E(f"S.data.sales.find(s=>s.id==='{sid}').items[0].blockId")
        before = E(f"(()=>{{const L=D().ledger.get('{cid}');return {{bal:L.balance,del:L.m3del,roy:D().royDue}}}})()")
        item = E(f"S.data.sales.find(s=>s.id==='{sid}').items[0]")
        sale = E(f"S.data.sales.find(s=>s.id==='{sid}')")
        E(f"go('adjustForm',{{blockId:'{bid}'}})")
        newL = round(item["length"] - 20)
        pg.fill("#f_length", str(newL)); pg.fill("#f_rate", str(item["rate"] - 200))
        exp_m3 = round(newL * item["width"] * item["height"] / 1e6, 3)
        exp_amt = round(exp_m3 * (item["rate"] - 200), 2)
        exp_diff = round(exp_amt - item["amount"], 2)
        exp_vat = round(exp_diff * sale["vatRate"] / 100, 2) if sale["vat"] else 0
        exp_tot = round(exp_diff + exp_vat, 2)
        ok(pg.text_content("#aM3") == f"{exp_m3:,.3f}", "adjustment new m3 live", pg.text_content("#aM3"))
        click('[data-a="save-adjust"]')
        ok("details" in toast().lower(), "adjustment needs details", toast())
        pg.fill("#f_note", "Customer found crack, re-measured together"); pg.fill("#f_measuredBy", "Site team")
        click('[data-a="save-adjust"]')
        aid = E(f"S.data.adjustments.find(a=>a.blockId==='{bid}').id")
        a = E(f"S.data.adjustments.find(a=>a.id==='{aid}')")
        ok(a["status"] == "pending" and abs(a["diff"]["total"] - exp_tot) < 0.006, "adjustment stored with correct difference", str(a["diff"]))
        ok(abs(E(f"D().ledger.get('{cid}').balance") - before["bal"]) < 0.001, "balance unchanged before passing")
        E(f"go('adjustForm',{{blockId:'{bid}'}})"); pg.fill("#f_length", "100"); pg.fill("#f_note", "again"); click('[data-a="save-adjust"]')
        ok("already waiting" in toast(), "one waiting adjustment per block", toast())
        E("go('adjust',{},true)")
        E("S.viewAs='finance'"); E(f"S.modal={{col:'adjustments',id:'{aid}'}};render()"); click('[data-a="passadj"]')
        ok("Another approver" in toast(), "finance can't pass own adjustment", toast())
        E("S.viewAs=null"); E(f"S.modal={{col:'adjustments',id:'{aid}'}};render()"); click('[data-a="passadj"]')
        ok(E(f"S.data.adjustments.find(a=>a.id==='{aid}').status") == "passed", "owner passes adjustment")
        after = E(f"(()=>{{const L=D().ledger.get('{cid}');return {{bal:L.balance,del:L.m3del,roy:D().royDue}}}})()")
        ok(abs((after["bal"] - before["bal"]) + exp_tot) < 0.006, "customer balance changed by the adjustment", f"{before} {after} {exp_tot}")
        ok(abs((after["del"] - before["del"]) - (exp_m3 - item["m3"])) < 0.0006, "customer m3 delivered changed", f"{before} {after}")
        ok(abs((after["roy"] - before["roy"]) - round(exp_diff * sale["royaltyPct"] / 100, 2)) < 0.006, "royalty changed by adjustment")
        ok(abs(E(f"D().SV(S.data.sales.find(s=>s.id==='{sid}')).total") - (sale["total"] + exp_tot)) < 0.006, "truck total after adjustment")
        ok(E(f"S.data.sales.find(s=>s.id==='{sid}').total") == sale["total"], "original truck record never changed")
        st = E(f"(()=>{{const d=DOCS.statement('{cid}');return d.blocks[1].t.tot[4]}})()")
        ok(st == E(f"fm(D().ledger.get('{cid}').balance)"), "statement balance = ledger balance", st)
        r = E("rangeReport(thisMonth()+'-01',today())")
        ok(r["adjN"] >= 1 and abs(r["adjSaleTotal"] - exp_tot) < 0.006, "report counts the adjustment")

        # ---------- yard adjustment + stale check ----------
        yb = E("D().yard[0].id"); ym3 = E("D().yard[0].m3")
        E(f"go('adjustForm',{{blockId:'{yb}'}})"); pg.fill("#f_height", "50"); pg.fill("#f_note", "Re-measured"); click('[data-a="save-adjust"]')
        ya = E(f"S.data.adjustments.find(a=>a.blockId==='{yb}'&&a.status==='pending').id")
        E(f"S.modal={{col:'adjustments',id:'{ya}'}};render()"); click('[data-a="passadj"]')
        ok(E(f"D().beff.get('{yb}').m3") != ym3 and E(f"D().yard.find(b=>b.id==='{yb}').adjusted"), "yard block measure replaced after passing")
        ok(E(f"S.data.blocks.find(b=>b.id==='{yb}').m3") == ym3, "original block record kept")
        yb2 = E("D().yard.find(b=>!b.adjusted).id")
        E(f"go('adjustForm',{{blockId:'{yb2}'}})"); pg.fill("#f_height", "60"); pg.fill("#f_note", "x"); click('[data-a="save-adjust"]')
        ya2 = E(f"S.data.adjustments.find(a=>a.blockId==='{yb2}'&&a.status==='pending').id")
        E(f"(()=>{{const b=D().beff.get('{yb2}');S.raw.sales.push({{id:'s2',no:'S2',date:today(),customerId:'{cid}',items:[{{blockId:b.id,code:b.blockId,grade:b.grade,length:b.length,width:b.width,height:b.height,m3:b.m3,rate:1000,amount:r2(b.m3*1000)}}],subtotal:r2(b.m3*1000),vat:false,vatRate:15,vatAmt:0,total:r2(b.m3*1000),royaltyPct:5,royaltyAmt:r2(b.m3*50),status:'approved',createdBy:'x'}});changed()}})()")
        E(f"S.modal={{col:'adjustments',id:'{ya2}'}};render()"); click('[data-a="passadj"]')
        ok("changed after" in toast() and E(f"S.data.adjustments.find(a=>a.id==='{ya2}').status") == "pending", "stale adjustment refused", toast())
        ok(any(c["title"].startswith("Adjustments that no longer") and c["items"] for c in E("runChecks()")), "data check finds stale adjustment")
        E(f"S.modal={{col:'adjustments',id:'{ya2}'}};render()"); click('[data-a="rejectask"]'); pg.fill("#reason", "Block was sold"); click('[data-a="rejectyes"]')
        ok(E(f"S.data.adjustments.find(a=>a.id==='{ya2}').status") == "rejected", "adjustment rejected with reason")
        E("S.raw.sales=S.raw.sales.filter(s=>s.id!=='s2');changed()")

        # ---------- costs add up; blocks with a waiting adjustment can't be loaded; yard value follows the new measure ----------
        rr = E("rangeReport('2000-01-01','2099-12-31')")
        parts = rr["fuel"]+rr["food"]+rr["other"]+rr["repair"]+rr["partsUsed"]-rr["stockAdj"]+rr["pt"]["gross"]+rr["pt"]["pr"]+rr["roy"]
        ok(abs(parts-rr["cost"]) < 0.02, "cost lines add up to total cost (before VAT)", f"{parts} {rr['cost']}")
        yb3 = E("D().yardFree.find(b=>!b.adjusted).id"); o3 = E(f"D().beff.get('{yb3}')")
        E("S.viewAs='manager'"); E(f"go('adjustForm',{{blockId:'{yb3}'}})"); pg.fill("#f_length", str(round(o3["length"]/2))); pg.fill("#f_note", "half"); click('[data-a="save-adjust"]'); E("S.viewAs=null")
        a3 = E(f"S.data.adjustments.find(a=>a.blockId==='{yb3}'&&a.status==='pending')")
        exp3 = E(f"autoPrice('{o3['grade']}',{a3['new']['m3']},{json.dumps(a3['old'])})")
        ok(abs(a3["new"]["price"]-exp3) < 0.01 and a3["new"]["price"] < o3["price"], "yard value recalculated for user without price rights", str(a3["new"]))
        ok(not E(f"D().yardFree.some(b=>b.id==='{yb3}')"), "block with waiting adjustment not offered for loading")
        E(f"S.modal={{col:'adjustments',id:'{a3['id']}'}};render()"); click('[data-a="passadj"]')
        ok(E(f"S.data.adjustments.find(a=>a.id==='{a3['id']}').status") == "passed", "owner passes manager's adjustment")

        # ---------- refund ----------
        bal = E(f"D().ledger.get('{cid}').balance")
        E(f"go('paymentForm',{{customerId:'{cid}',kind:'refund'}})"); pg.fill("#f_base", str(round(bal * 2 + 1000))); pg.fill("#f_ref", "R-1"); pg.fill("#f_note", "Order reduced")
        click('[data-a="save-payment"]'); ok("more than the advance" in toast(), "refund above balance refused", toast())
        pg.fill("#f_base", "1000"); pg.uncheck("input[name=vat]"); click('[data-a="save-payment"]')
        ok(abs(E(f"D().ledger.get('{cid}').balance") - (bal - 1000)) < 0.006, "refund lowers the balance")
        ok(E("D().cash.some(e=>e.cat==='Refund to customer'&&e.dir==='out'&&e.amount===1000)"), "refund is money out")

        # ---------- stock count ----------
        pid = E("act('parts')[0].id")
        E(f"go('stockCountForm',{{partId:'{pid}'}})"); pg.fill("#f_counted", "3"); pg.fill("#f_note", "Monthly count"); click('[data-a="save-count"]')
        ok(E(f"D().stock.get('{pid}')") == 3, "stock equals the count")

        # ---------- no cancel anywhere, inactive master data ----------
        for col in ["blocks", "sales", "payments", "expenses", "maintenance", "moves", "cash", "machines", "customers", "adjustments"]:
            i = E(f"(S.data['{col}'][0]||{{}}).id")
            if i:
                E(f"S.modal={{col:'{col}',id:'{i}'}};render()")
                ok(pg.locator('[data-a="cancelask"],[data-a="cancelyes"]').count() == 0, f"no cancel button on {col}")
        E("S.modal=null;render()")
        mid = E("act('machines')[0].id")
        E(f"S.modal={{col:'machines',id:'{mid}'}};render()"); click('[data-a="toggleactive"]')
        ok(E(f"S.data.machines.find(m=>m.id==='{mid}').active") is False, "machine marked inactive")
        E("go('expenseForm')"); ok(pg.locator(f'#f_machineId option[value="{mid}"]').count() == 0, "inactive machine hidden from new entries")
        E("go('expenses',{},true)")

        # ---------- expense reject, unsaved guard, attendance lock ----------
        E("go('expenseForm')"); pg.fill("#f_payee", "Big supplier"); pg.fill("#f_base", "50000"); click('[data-a="save-expense"]')
        eid = E("S.data.expenses.find(e=>e.payee==='Big supplier').id")
        E(f"S.raw.expenses.find(e=>e.id==='{eid}').status='pending';changed();S.modal={{col:'expenses',id:'{eid}'}};render()")
        click('[data-a="rejectask"]'); pg.fill("#reason", "Wrong supplier"); click('[data-a="rejectyes"]')
        ok(E(f"S.data.expenses.find(e=>e.id==='{eid}').status") == "rejected", "expense rejected")
        E("go('blockForm')"); pg.fill("#f_length", "123"); click('[data-a="back"]')
        ok(E("S.view") == "blockForm" and E("S.modal&&S.modal.type") == "confirm", "leaving a typed form asks first")
        click('[data-a="confirmyes"]'); ok(E("S.view") == "blocks", "leave confirmed")
        prun = E("S.data.payrun[0]&&S.data.payrun[0].id")
        if prun:
            day = prun + "-10"; emp = E("act('employees')[0].id")
            beforeMark = E(f"(D().att.get('{day}')||{{}})['{emp}']||''")
            E(f"go('attendance',{{day:'{day}'}})")
            ok(pg.locator('[data-a="att"]').count() == 0, "attendance buttons locked after payroll saved")
            E(f"ACT.att({{dataset:{{id:'{emp}',v:'A'}}}})"); pg.wait_for_timeout(80)
            ok(E(f"(D().att.get('{day}')||{{}})['{emp}']||''") == beforeMark, "attendance can't change after payroll")

        # ---------- month close: only ended months, Owner reopens ----------
        lm = E("addDays(thisMonth()+'-01',-1).slice(0,7)")
        E(f"ACT.closemonth({{dataset:{{v:thisMonth()}}}})"); click('[data-a="confirmyes"]'); pg.wait_for_timeout(80)
        ok(not E("isClosed(today())") and "ended" in toast(), "current month can't be closed", toast())
        E(f"S.raw.sales.filter(s=>s.status==='pending'&&(s.date||'').startsWith('{lm}')).forEach(s=>s.status='rejected');S.raw.expenses.filter(e=>e.status==='pending'&&(e.date||'').startsWith('{lm}')).forEach(e=>e.status='approved');changed()")
        E(f"ACT.closemonth({{dataset:{{v:'{lm}'}}}})"); click('[data-a="confirmyes"]'); pg.wait_for_timeout(80)
        ok(E(f"isClosed('{lm}-15')"), "last month closed", toast())
        E("go('blockForm')"); pg.fill("#f_date", lm + "-15"); pg.fill("#f_length", "100"); pg.fill("#f_width", "100"); pg.fill("#f_height", "100"); click('[data-a="save-block"]')
        ok("closed" in toast(), "no new entries in a closed month", toast())
        E("S.viewAs='finance'"); E(f"ACT.reopenmonth({{dataset:{{v:'{lm}'}}}})"); click('[data-a="confirmyes"]'); pg.wait_for_timeout(80)
        ok(E(f"isClosed('{lm}-15')"), "finance can't reopen a month")
        E("S.viewAs=null;S.dirty=false"); E(f"ACT.reopenmonth({{dataset:{{v:'{lm}'}}}})"); click('[data-a="confirmyes"]'); pg.wait_for_timeout(80)
        ok(not E(f"isClosed('{lm}-15')"), "owner reopens month")

        # ---------- expenses and payroll maker-checker, payroll never deleted ----------
        E("S.viewAs='finance';S.dirty=false;go('expenseForm')"); pg.fill("#f_payee", "Finance own"); pg.fill("#f_base", "90000"); click('[data-a="save-expense"]')
        fe = E("S.data.expenses.find(e=>e.payee==='Finance own')")
        ok(fe["status"] == "pending", "finance's own big expense waits for approval")
        E(f"S.modal={{col:'expenses',id:'{fe['id']}'}};render()"); click('[data-a="approveexp"]')
        ok(E(f"S.data.expenses.find(e=>e.id==='{fe['id']}').status") == "pending" and "Another approver" in toast(), "finance can't approve own expense", toast())
        E("S.viewAs=null;S.modal=null")
        mo = E("thisMonth()")
        E(f"go('payroll',{{mo:'{mo}'}})")
        if pg.locator('[data-a="savepay"]').count():
            click('[data-a="savepay"]'); n1 = E(f"S.data.payrun.find(p=>p.id==='{mo}').totals.net")
            click('[data-a="unsavepay"]')
            ok(E(f"S.data.payrun.find(p=>p.id==='{mo}').status") == "draft", "reopened payroll is kept as draft, not deleted")
            ok(E(f"S.raw.log.some(l=>l.col==='payrun'&&l.changes&&l.changes.status)"), "payroll reopen logged with before/after")
            click('[data-a="savepay"]')
            ok(E(f"S.data.payrun.find(p=>p.id==='{mo}').status") == "saved" and len(E(f"S.data.payrun.find(p=>p.id==='{mo}').history")) == 1, "payroll saved again with history")

        # ---------- quarry access for a member ----------
        acc = E(f"""(()=>{{const sv=[S.demo,S.meId];S.demo=false;S.meId='u9';S.raw.members.push({{id:'u9',role:'manager',quarries:['{q2}'],active:true}});
            const r=myQuarries().map(q=>q.id);S.raw.members=S.raw.members.filter(m=>m.id!=='u9');S.demo=sv[0];S.meId=sv[1];return r}})()""")
        ok(acc == [q2], "member sees only their quarries", str(acc))

        # ---------- add a user by searching the company ----------
        E("S.demo=false;S.isOwner=true;S.user={search:async q=>q.toLowerCase().startsWith('ab')?[{id:'u_abebe',name:'Abebe Tesfaye',avatar:'',guest:false}]:[],profiles:async ids=>({})};go('users')")
        pg.fill("[data-usearch]", "Ab"); pg.wait_for_timeout(500)
        ok(pg.locator('.row:has-text("Abebe Tesfaye")').count() == 1, "people search shows the match")
        pg.locator('.row:has-text("Abebe Tesfaye")').click(); pg.wait_for_timeout(100)
        ok(E("S.view") == "userEdit" and E("S.params.id") == "u_abebe", "picking a person opens their access form")
        pg.check("input[name=pm_blocks_v]"); click('[data-a="save-user"]')
        ok(E("S.raw.members.some(m=>m.id==='u_abebe'&&m.role==='manager'&&m.perm.blocks.includes('v'))"), "new user saved with role and ticks")
        ok(E("nameOf('u_abebe')") == "Abebe Tesfaye", "new user's name shown")
        E("S.demo=true;S.isOwner=false;S.user=null;S.dirty=false")

        # ---------- audit log has before/after ----------
        ok(E("S.raw.log.some(l=>l.changes&&l.changes.status&&l.changes.status[1]==='passed')"), "log keeps before/after values")

        # ---------- data check catches a duplicate ----------
        E("(()=>{const b=S.raw.blocks.find(x=>(x.quarryId||'main')==='main');S.raw.blocks.push({...b,id:'dupb'});changed()})()")
        ok(any(c["title"] == "Same block number used twice" and c["items"] for c in E("runChecks()")), "data check finds duplicate numbers")
        E("S.raw.blocks=S.raw.blocks.filter(b=>b.id!=='dupb');changed()")

        # ---------- dashboard ----------
        E("go('dash',{from:thisMonth().slice(0,4)+'-01-01',to:today()})")
        ok(pg.locator(".viz .bk").count() > 0 and pg.locator(".viz .hb").count() > 0, "dashboard charts drawn")
        E("go('dash')"); ok(pg.locator(".viz .bk").count() > 0, "dashboard per-day chart drawn")

        # ---------- prices hidden without price rights ----------
        E("S.viewAs='manager'"); E("go('customers')")
        ok("Balance" not in pg.inner_text(".main") and "m³ left" in pg.inner_text(".main"), "manager sees m3, not money, for customers")
        E(f"S.modal={{col:'sales',id:'{sid}'}};render()"); ok(pg.locator('[data-k="invoice"]').count() == 0, "no invoice button without price rights")
        E("S.modal=null;S.viewAs=null")

        # ---------- attendance first mark is logged ----------
        emp2 = E("act('employees')[1].id"); dd = E("addDays(monthEnd(thisMonth()),3)")
        E(f"go('attendance',{{day:'{dd}'}})"); E(f"ACT.att({{dataset:{{id:'{emp2}',v:'P'}}}})"); pg.wait_for_timeout(80)
        ok(E(f"S.raw.log.some(l=>l.col==='attendance'&&l.text.includes('{dd}')&&l.text.includes('→ P'))"), "first attendance mark logged")

        # ---------- every view, every role ----------
        views = ["quarries","home","dash","blocks","photos","sales","approvals","adjust","adjustForm","customers","royalty","machines","maintenance","store",
                 "stockCountForm","expenses","attendance","payroll","cash","reports","summary","admin","users","settings","check","activity","data","quarryForm"]
        for r_ in ["owner","admin","manager","sales","store","finance"]:
            E(f"S.viewAs={'null' if r_=='owner' else repr(r_)}")
            for v in views:
                E(f"S.dirty=false;go('{v}')")
        E("S.viewAs=null")
        E(f"go('customer',{{id:'{cid}'}})"); E(f"S.modal={{col:'blocks',id:'{bid}'}};render()")

        # ---------- PDFs + Excel ----------
        rk = E("thisMonth().slice(0,4)+'-01-01|'+today()")
        pay = E("S.data.payments.find(p=>p.kind==='refund').id")
        for k, i in [("delivery", sid), ("invoice", sid), ("statement", cid), ("receipt", pay), ("adjNote", aid), ("payroll", "2026-10"), ("payslips", "2026-10")] + \
                    [(k, rk) for k in ["adjList","trucks","expensesList","maint","royaltyList","store","cashbook","attendance","report","summary","blocksList","machinesList"]]:
            if k in ("payroll", "payslips") and not E(f"S.data.payrun.some(p=>p.id==='{i}')"):
                continue
            E(f"doPDF('{k}','{i}')"); pg.wait_for_timeout(250)
        f, t = rk.split("|")
        E(f"doXlsx(Object.keys(XS),'{f}','{t}')"); pg.wait_for_timeout(900)
        E("go('data')"); click('[data-a="backup"]'); pg.wait_for_timeout(150)
        ok(E("lastBackup()") == E("today()"), "backup logged")
        files = E("(window.__files||[]).map(x=>x.f)")
        for x in E("window.__files||[]"):
            (OUT / x["f"]).write_bytes(bytes(x["d"]))
        ok(any("Adjustment-" in x for x in files), "adjustment note printed")
        ok(sum(1 for x in files if x.endswith(".pdf")) >= 17, "all PDFs made", str(len(files)))
        b.close()

    print("files:", files)
    print(f"{len(CHECKS)} checks passed")
    if errors:
        print("PAGE ERRORS:", errors); sys.exit(1)
    print("OK - all flows passed, outputs in tests/out/")

if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print(e); print(f"{len(CHECKS)-1} checks passed before the failure"); sys.exit(1)
