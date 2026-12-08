# Quarry Management: handoff

Granite quarry management app (company name, address and bank are typed in Settings; no real names are in the code).
This file explains what the app does, how it is built, the data, the rules and calculations, and what to build next.
It is written so any developer can continue the work.

- Hosted preview: the shared app link (data kept in the preview's online database). Production: self-hosted, see `INSTALL.md`.
- Code: `app/index.html` (one file, about 1,600 lines of HTML, CSS and plain JavaScript, no build step). Version 2.0.
- Sample data: `sample-data/sample-backup.json` (same shape as the in-app "Download full backup")
- Test: `tests/smoke_test.py` (Playwright: 66 checks with exact numbers, every flow, every role, every PDF and Excel)

**Read section 0 first.** It describes version 2.0 and overrides older statements further down where they differ.

---

## 0. Version 2.0: many quarries, block adjustment, no cancel, dashboard, audit

### 0.1 Many quarries
- The app opens on **Quarries** (company home): one card per quarry with yard m³, m³ made and sold this month, cash + bank, sales, cost per m³ and waiting approvals, plus an "All quarries this month" comparison table. **Add quarry** (Admin/Owner) and **Open** buttons. Header chip and side menu show the open quarry; tap to switch. The last opened quarry is remembered on the phone.
- Collection `quarries`: `{name, code, location, licence, manager, note, active, <per-quarry settings>}`. The first quarry has the fixed id `main`; it exists even before a `quarries/main` doc is written.
- **Scope rule.** Every operational record carries `quarryId`. Records without it (all data from v1) belong to `main`. Shared, company-wide collections: `quarries, customers, members, requests, log`.
- Attendance, payroll and month-close docs use readable ids `<quarryId>_<date or month>` with fields `_q` and `_k`; old ids (date or month only) belong to `main`. In code `S.raw` holds everything; `rescope()` builds `S.data` for the open quarry and gives those docs their plain key as `id`, so views work unchanged. `withQuarry(q, fn)` runs any view logic for another quarry (used by the company home and the customer page).
- **Per-quarry settings** (stored on the quarry doc): block prices per type, royalty %, cutter limits, expense approval limit, opening cash and bank. **Company settings** (`config/app`): name, TIN, bank, VAT, withholding, pension, income tax bands. New quarries start with opening balances 0 and the company price list until set.
- **Numbers** carry the quarry code: `ALN-B261104-01`, `ALN-D261104-01`, `ALN-A261104-01` (main without a code keeps the old style). Highest number that day + 1.
- **User access per quarry**: `members/<id>.quarries` = list of quarry ids, empty = all quarries (also future ones). Set in Users & access.
- Customers are shared; balances are per quarry (an advance paid to one quarry is used for that quarry's trucks). The customer page shows the open quarry and lists balances in the other quarries.

### 0.2 Block adjustment (re-measure)
Used when a block is not good or a customer has a genuine issue: the block is re-measured and the measure and/or price change.
- Screen **Sales → Block adjustments**: list (Waiting / Passed / Rejected / All in dates), register PDF and Excel. **New block adjustment**: search a block by ID, customer or truck no.; it can be a **sold block** (on an approved or delivered truck) or a **yard block**. Blocks on a truck that is still waiting approval can't be adjusted.
- The form shows **Old** (the current values, including earlier passed adjustments) next to **New** (type, L, W, H → m³ live; rate for a sold block; value for a yard block), the **effect** (m³ change, amount, VAT and total change, royalty change, customer m³ delivered / m³ left / money balance before → after, amount in words), reason, details, measured by, date and photos.
- **Process**: write → *waiting to pass* → **Owner or Finance passes** (or rejects with a reason). The writer can't pass their own (maker-checker; Owner excepted). Only one waiting adjustment per block. Nothing changes in balances until it is passed. **Print adjustment** gives the adjustment note PDF: old / new / change table, credit or extra charge with VAT, amount in words, the customer's balance, and signature lines (measured by, customer, written by, passed by).
- **Record** `adjustments`: `no, date, blockId, code, kind ('sale'|'yard'), saleId, saleNo, customerId, reason, note, measuredBy, old{grade,length,width,height,m3, rate,amount | price}, new{…same…}, diff{m3, amount, vat, total, roy | price}, vatRate, royaltyPct, photos, status (pending|passed|rejected), passedBy/At, passDate, rejectedBy/At/Reason`.
- **Algorithm**
  - `new.m3 = L×W×H/1,000,000` (3 dec.). Sold: `new.amount = round2(new.m3 × new.rate)`, `diff.amount = new.amount − old.amount`, `diff.vat = round2(diff.amount × truck VAT%)` (0 if the truck had no VAT), `diff.total = diff.amount + diff.vat`, `diff.roy = round2(diff.amount × truck royalty%)`. Yard: `diff.price = new.price − old.price` (new value follows the price list × new m³ unless typed).
  - The original block and truck records are **never changed**. `derive()` applies passed adjustments in pass order: the block's effective measure (`d.beff`) and the truck line's effective m³/rate/amount (`d.sv`). Effective truck totals = original + Σ diffs (credit-note method, so VAT rounding stays exact).
  - Customer ledger: delivered value = Σ effective truck totals, m³ delivered = Σ effective line m³. So `balance` rises by `−diff.total` and `m³ left` rises by `−diff.m3` for a down-measure.
  - Reports and royalty are period based: an adjustment counts in the period of its **pass date** (sales, VAT, royalty, sold m³ and a separate "Re-measure adjustments m³" production line). Closed months stay fixed.
  - **Stale check** at passing: the block's current values must still equal `old` (same kind, type, m³, rate/amount or value). If the block was sold, re-adjusted or changed meanwhile, passing is refused; reject it and write a new one.
- The statement PDF shows trucks at their original total and each adjustment as its own credit or debit line, so the running balance equals the ledger.

### 0.3 No cancel, no delete
- There is no cancel or delete button on any saved entry. Old cancelled records from v1 still show as "Cancelled in the old version" and are left out of totals.
- Corrections are new entries: **Block adjustment**, **Stock count** (store: counted qty vs app qty, booked at average price, `moves.type='adj'`, a shortage counts as cost), **Refund to customer** (customer advance form, kind `refund`, lowers the advance, money out, can't exceed the advance left or the money in that account), **Cash correction** (category "Correction" in money in / out, note required).
- Waiting items are decided, not cancelled: loadings, expenses and adjustments can be **rejected** with a reason by Owner/Finance.
- Master data (machines, workers, parts, customers, permits) is **marked inactive** (and back), hidden from new entries, kept in history.
- A saved but unpaid payroll can be reopened as a draft (logged). Attendance is locked once the month's payroll is saved or the month is closed.

### 0.4 Audit rules in the code
- Maker-checker on loading approval and adjustment passing. Approvals check status (only waiting items), permission and the closed month again inside the handler, not only in the screen.
- Closed month: no new entries, approvals or salary payment dated in it; Owner can reopen (logged).
- Every `upd()` writes the **before → after** values into the log (`log.changes`); settings and user access changes too. Each log row has `quarryId`. Activity log filters this quarry / all quarries and searches what or who.
- **Data check** (Admin): duplicate numbers, a block on two approved trucks, truck lines with missing blocks or customers, truck totals that don't add up, adjustments that no longer match the block, parts below zero, expenses waiting > 7 days, payroll totals, cash or bank below zero, customers who owe, records without "added by".

### 0.5 Dashboard
Overview → **Dashboard** for the open quarry and any date range: KPI tiles (net m³ produced, m³ in yard, m³ sold, trucks, sales, cash, bank, quarry cost, cost per m³, VAT to pay, royalty still to pay), **Needs attention** list, charts (production vs sales m³ and money in vs out by day, or by month for ranges over 62 days; yard stock by type; cost by kind; cost by machine), customer balances and adjustments in the period. Each part shows only if the user has rights to it. Charts: hover or tap for values, "Show as table" under each, colours from the validated reference palette (light and dark).

### 0.6 Version 2.1: mining licence per quarry, truck plate only
- The permits section is gone. Each quarry has **one mining licence**, entered on the Add / Edit quarry form: licence name, number, issued by, issue date, expiry date, photo or scan. Stored on the quarry doc as `licName, licence, licAuthority, licIssue, licExpiry, licPhotos`.
- The licence shows on **Royalty & licence** (Valid / Expires soon / Expired), on the quarry card on the Quarries home, as a Home and Dashboard warning when it is missing, expiring within 30 days or expired, on the delivery note ("Mining licence" line), and as a "Mining licence" sheet in the Excel export. Old `permits` records and `sales.permitId` are ignored.
- **Truck loading: only the plate number is required.** Driver, phone, driver licence, transporter, destination, waybill and weight are optional.

### 0.6a Version 2.3: block number on the form
- The New block form shows the **block number** (auto: quarry code + B + date + running number). It follows the date. It can be typed over when a block is marked with another number; typed numbers are upper-cased, must be unique in the quarry, and the record carries `manualNo: true` with the auto number in the log.

### 0.6b Version 2.4: bank/cash split, price per m³, daily stock entry
- **Truck loading, bank / cash split**: fields "Bank amount (incl. VAT)" and "Cash amount" under the total. Default all bank; typing one fills the other so bank + cash = total (checked on save). Stored as `sales.payBank`, `sales.payCash`; shown on the truck detail, on the invoice totals box (when cash > 0) and in the Trucks Excel. VAT is still worked out on the whole sub-total; the split only says how the customer pays.
- **Block form shows price per m³ × m³**: "Price per m³" (from the quarry price list, editable) and "Block value" (rate × m³, editable). Stored as `blocks.ratePerM3` and `blocks.price`. The selling price is still the rate per m³ set at truck loading.
- **Add today's blocks** (Blocks & yard → second button): one date and face, up to 10 rows of type, L, W, H with live m³; empty rows skipped; numbers given in order; price from the price list; blocks with cracks are added one by one with a photo.

### 0.7 New and changed areas and roles
- New permission area `adjust` (Block adjustments). Approve on `adjust` is Finance/Owner only. The old "Cancel" tick is gone; "Edit / status" covers delivery, machine state and inactive.
- Admin menu adds **Data check**; Overview adds **Dashboard** and **All quarries**.

---

## 1. What the app does

Phone-first, works on a computer too. On a phone the ☰ button in the header opens the full menu as a slide-in drawer (same menu as the left column at 960 px and wider), with the quarry switcher at the top. Minimal, big buttons, few taps.
Home has three quick buttons: **Add block**, **Write expense**, **Truck load**, then tiles grouped by section.

| Section | Screens | What it does |
|---|---|---|
| Production | Blocks & yard, Daily photos | Add block (L × W × H cm → m³, type, crack, price from price list, photos). Yard list, by-date list, PDF and Excel. Daily quarry and machine photo log. |
| Sales | Truck loading, Approvals, Customers, Royalty & licence | Load a truck: choose customer, tick yard blocks, rate per m³ (from the customer's agreed rate, else the price list), VAT tick, royalty %, permit, full truck details, photos. Every loading waits for Owner or Finance approval. Delivery note PDF (no prices), sales invoice PDF (prices, VAT). Customers with advances (VAT, 3% withholding), balances by block type, statement PDF. Royalty due and paid, permits with expiry warnings. |
| Operations | Machines, Maintenance, Store, Expenses | Machines with cost history (fuel, repairs, parts). Maintenance takes parts out of store. Store: parts with photos, stock in, issue, average price, low-stock warning, store report PDF. Expenses with VAT and FS number, approval above a limit. |
| People | Attendance, Payroll | Daily P / A / L, "mark everyone present". Monthly payroll from attendance: basic, allowance, pension, income tax by bands, advance, other deductions, net. Save → pay (to cashbook) → payroll sheet and payslips PDF. |
| Money & reports | Cashbook, Reports, Summary & export | Cash and bank as two balances; most entries post by themselves. Month close. Reports and summary for any date range, PDF and Excel (one area or all in one workbook). |
| Admin | Users & access, Settings, Activity log, Backup & data | Tick-box permissions per user. Company, prices, VAT, withholding, royalty, pension, tax bands, cutter limits, opening balances. Full activity log. Backup download, restore, remove sample data. |

Every list that is a report has a **date range** (From / To + This month, Last month, This quarter, This year) and, where the user has rights, **PDF** and **Excel** buttons.

---

## 2. Roles and permissions

Each user has a **role** (a starting template) and a **tick grid**: 12 areas × 7 actions.

- Areas: `blocks, photos, sales, customers, royalty, machines, store, expenses, att, pay, cash, reports` (+ `admin` = users and settings).
- Actions: `v` View, `a` Add, `e` Edit (status changes), `c` Cancel, `p` Approve, `x` Print, `o` Export.
- Stored per user in `members/<userId>` as `{role, perm: {area: "vaecpxo"}, active}`.

Fixed rules (in code, not tickable):
- **Owner** (the artifact owner) can do everything.
- **Approve** on `sales` (truck loading), `expenses` and `pay` (pay salaries) is only possible for the **Finance** role or the Owner (`LOCKP`).
- `admin` area only for role **Admin** or Owner.
- Prices on loadings are hidden from anyone without `sales:p` or `customers:a` (`priceOK()`).

Role templates (`TPL` in code): Admin, Quarry Manager, Sales, Store Keeper, Finance.
New staff either open the link and tap **Request access**, or Owner/Admin adds them directly: Users & access → **Add a user** searches people in the company by name (`user.search`, needs the `profile` scope), then opens the access form with role, quarries and ticks. The person must also be able to open the app link (Share menu).

Important: in the prototype these permissions are enforced in the app screens. The database itself only knows the share-menu levels (Contributor writes, Editor = admin). Real server-side enforcement is part of the next step (section 8).

---

## 3. Data model

All records are JSON documents. Common fields on every record: `createdBy` (user id), `createdAt` (ISO), `status` (`ok` | `cancelled` | flow status), `photos` (array of `{f: fullId, t: thumbId}`), `sample: true` on sample data.
**Nothing is deleted or cancelled** (see 0.3). `status:'cancelled'` exists only on old v1 data. Operational records also carry `quarryId` (see 0.1).

| Collection | Key fields |
|---|---|
| `blocks` | `blockId` (Byymmdd-nn), `date`, `face`, `grade` (Jackhammer / Wire Saw / Boulder), `length`, `width`, `height` (cm), `m3`, `price`, `crack` (Yes/No), `oversize` (bool), `note` |
| `customers` | `name`, `phone`, `tin`, `address`, `vatReg` (Yes/No), `note` |
| `payments` (customer advances) | `customerId`, `date`, `grade` (+ Mixed), `m3`, `rate` (agreed ETB/m³), `base`, `vat` (bool), `vatAmt`, `total`, `wht` (bool), `whtAmt`, `whtCert`, `net` (received), `account` (cash/bank), `method`, `ref`, `fs`, `note` |
| `sales` (truck loadings) | `no` (Dyymmdd-nn), `date`, `customerId`, `items[]` `{blockId, code, grade, length, width, height, m3, rate, amount}`, `subtotal`, `vat`, `vatRate`, `vatAmt`, `total`, `fs`, `royaltyPct`, `royaltyAmt`, `permitId`, `truck{plate, trailer, driver, phone, licence, transporter, destination, waybill, weight}`, `note`, `status` (pending → approved → delivered, or rejected), `approvedBy/At`, `rejectedBy/At`, `rejectReason`, `deliveredBy/At` |
| `expenses` | `type` (Fuel/Food/Other), `payee`, `date`, `base`, `vat`, `vatAmt`, `total`, `fs`, `litres`, `machineId`, `account`, `status` (pending/approved), `approvedBy/At`, `note` |
| `machines` | `name`, `type`, `number`, `purchaseDate`, `state` (Working/Repair/Idle) |
| `maintenance` | `machineId`, `date`, `problem`, `parts[]` `{partId, qty, unitCost}`, `labour`, `outside`, `account`, `note` |
| `parts` | `name`, `code`, `unit`, `minQty` |
| `moves` (store) | `type` (in/out), `partId`, `qty`, `unitPrice` (in) or `unitCost` (out, = average price at issue), `supplier`, `machineId`, `maintId`, `purpose`, `account`, `date` |
| `employees` | `name`, `job`, `phone`, `payType` (daily/monthly), `rate` (daily), `salary` (monthly), `startDate` |
| `attendance` | doc id = date `YYYY-MM-DD`; fields `<employeeId>: 'P'|'A'|'L'` |
| `payrun` | doc id = month `YYYY-MM`; `rows[]` (one per worker, see 4.4), `totals`, `status` (saved/paid), `date`, `paidDate`, `account` |
| `cash` (manual money in/out) | `dir` (in/out), `category`, `account`, `amount`, `date`, `note` |
| `photos` (daily log) | `date`, `kind` (Quarry/Machine/Block yard/Other), `machineId`, `caption`, `photos[]` |
| `members` | doc id = user id; `role`, `perm`, `active`, `at`, `by` |
| `requests` | doc id = user id; `at` |
| `periods` | doc id = month; `closed: true` (month close) |
| `log` | `text`, `col`, `ref`, `createdBy`, `createdAt` (activity log) |
| `config/app` | settings: `company, brand, address, tin, phone, bank, bankAcc, priceJackhammer, "priceWire Saw", priceBoulder, vat, wht, royaltyPct, penE, penR, slabs, limitL/W/H, approvalLimit, openCash, openBank` |

Derived (never stored, computed in `derive()`): block state (yard / on truck / sold), stock and average price per part, customer ledgers, cashbook with running cash and bank balances, royalty due and paid, pending counts.

---

## 4. Calculations (please have the accountant confirm 4.4 and 4.5)

### 4.1 Blocks
- `m3 = L × W × H / 1,000,000` (cm → m³), 3 decimals.
- Price = `m3 × price list for the type` (editable).
- Oversize if any sorted dimension is larger than the sorted cutter limits (default 350 × 200 × 100 cm).

### 4.2 Customer advance
- `base` = m³ × agreed rate (or typed). `vatAmt = base × VAT%` if ticked. `total = base + vatAmt` (this is the customer's credit).
- Withholding (bank payments only, ticked): `whtAmt = base × 3%`. `net received = total − whtAmt` (goes to cash/bank).

### 4.3 Truck loading
- Line `amount = m3 × rate`. Default rate = the customer's latest agreed rate for that type, else the price list.
- `subtotal = Σ amount`, `vatAmt = subtotal × VAT%` if ticked, `total = subtotal + vatAmt`.
- `royaltyAmt = subtotal × royalty%` (before VAT).
- Only approved and delivered loadings count in sales, customer balances and royalty.
- Customer balance = Σ advance totals − Σ approved/delivered loading totals.

### 4.4 Payroll (from the factory app, Ethiopian rules as configured)
- Daily worker: `basic = present days × daily rate`.
- Monthly worker: `basic = salary − salary / 30 × absent days` (leave is paid).
- `gross = basic + allowance`.
- Pension employee 7% and employer 11% **on basic**.
- Income tax on gross by bands `[up to, rate %, deduct]`: `[2000,0,0], [4000,15,300], [7000,20,500], [10000,25,850], [14000,30,1350], [above,35,2050]`. `tax = max(0, gross × rate − deduct)`.
- `net = gross − pension(employee) − tax − advance − other deductions`.

### 4.5 Cashbook and reports
- Money in: customer advances (net received), manual money in.
- Money out: approved expenses (total), maintenance labour + outside, store purchases (qty × price), paid salaries (net), manual money out (royalty, pension, income tax, VAT payment, …).
- Quarry cost for a period = expenses before VAT + repairs + parts used + payroll gross + employer pension + royalty. Cost per m³ = cost ÷ m³ produced.
- VAT to pay = VAT on sales − VAT on expenses.

---

## 5. Documents (PDF) and exports

PDF style copies the VTMI Granite Factory app: A5 (A4 for registers), black and grey, company header with TIN, title, No. and Date top right, details in columns, plain tables with a bold total row, totals box with double rule, amount in words, signature lines, footer with bank account, print time and "Page x of y".

| PDF | Where | Notes |
|---|---|---|
| Delivery note | truck loading | **No prices.** Customer, destination, full truck details, permit, prepared by, approved by; blocks with type, face, L, W, H, m³, crack; signatures |
| Sales invoice | truck loading | Prices, VAT, total, words. Owner, Finance, Sales only |
| Advance receipt | customer advance | Sub-total, VAT, total, withholding, received, words |
| Customer statement | customer | Running balance, by block type |
| Truck register, Blocks, Expenses, Maintenance, Machine costs, Royalty, Store report, Cashbook, Attendance, Report, Summary | each screen | Date range |
| Payroll sheet, Payslips | payroll | Per month |

Excel (SheetJS): one sheet per area for the chosen dates, or all 13 areas plus a summary sheet in one workbook.

Libraries are loaded only when needed from cdnjs: jsPDF 2.5.1, jspdf-autotable 3.8.2, SheetJS (xlsx) 0.18.5.

---

## 6. How the code is organised (`app/index.html`)

Plain JavaScript, no framework. Top to bottom:

1. CSS design tokens (light theme with lime accent `#ccec78`, dark mode supported), then components.
2. Constants: `COLS`, `GRADES`, `DEF` (default settings), `AREAS`, `ACTS`, `ROLES`, `TPL`, `LOCKP`, `NAV`, `ICON`.
3. State `S` (data per collection, settings, view, params, modal, user).
4. Helpers: formatting (`fm`, `dlong`), `words()` (amount in words), `m3()`, `oversize()`.
5. Permissions: `role()`, `can(area, action)`, `priceOK()`.
6. `derive()`: all computed data, cached per data version `S.ver` (fast).
7. Writes: `add`, `upd`, `setDoc`, `delDoc`, `writeLog` (all go through `S.db`, or memory in preview).
8. Photos: `shrink()` (max 1600 px, ≤ 350 KB, plus a 360 px thumbnail), `uploadPhoto()`.
9. Views: `VIEWS.<name>()` return HTML strings; `render()` draws; `go(view, params)` navigates.
10. Detail sheet: `describe()`, `modalHTML()` (approve, reject, deliver, cancel, PDFs).
11. Forms: `recalc()` live totals; `SAVE['save-…']` handlers with validation.
12. PDF engine `makePDF()` + `DOCS.<kind>()`; Excel `XS.<key>` + `doXlsx()`.
13. Events: one delegated click handler (`data-a` attributes → `ACT` / `SAVE`), input and change handlers.
14. `init()`: connects to the runtime and subscribes to every collection.

### Runtime it depends on (hosted preview runtime, or `app/adapter.js` when self-hosted)
The app only talks to the outside world through the runtime object's `use(name)` (looked up by an encoded key in `init()`):
- `db`: `collection(c).onSnapshot()`, `collection(c).add()`, `doc('c/id').set() / update() / delete()`, `doc('config/app').onSnapshot()`
- `user`: `me()` (id, name, isOwner), `profiles(ids)` (names)
- `assets`: `upload(blob)` → `{id}`, served at `/_blob/<id>`
- `downloads`: `save({filename, data})`

Without a runtime (for example opened from disk), `use()` is missing and the app runs in **preview mode**: everything works in memory, nothing is saved. This is how the smoke test runs.

---

## 7. Known limits of the prototype

- Permissions are enforced in the app (screens and action handlers), not on the server. The database rules only know Contributor / Editor.
- Google Drive backup is manual (download backup, save to Drive).
- Sequence numbers (B…, D…) are made on the phone (highest number that day + 1). Two people saving at the same second could still get the same number; the app now warns Owner/Admin on Home when that happens. The server naming series in section 8 removes it.
- No offline queue: needs a signal to save (a banner now shows when the phone has no signal).
- Editing a saved record is not possible (only cancel and re-enter), on purpose for audit.
- Income tax bands and pension rates must be confirmed by the accountant.

---

## 7a. Version 1.0 (final prototype) changes

- **Safer numbers**: block and truck numbers use the highest number that day + 1 (never reuse after gaps or restores). Home warns Owner/Admin if two records share a number.
- **No double sale**: approving a loading is refused if any of its blocks is already on another approved/delivered truck, or the block was cancelled.
- **Expense reject**: Owner/Finance can reject a waiting expense with a reason (`status:'rejected'`, `rejectReason`, `rejectedBy/At`). Shown in approval history and the Expenses "Rejected" filter. Rejected expenses never count in cash, costs or machine costs.
- **Unsaved form guard**: leaving a half-filled form (Back, menu, browser close) asks first.
- **Photos**: a photo added by mistake can be removed (×) before saving.
- **Find blocks**: search by block ID or face in Blocks & yard; on Load a truck a finder appears when the yard has more than 8 blocks (ticked blocks stay visible).
- **Home alerts**: approved trucks not marked delivered after 2 days; no backup in 7 days (Owner/Admin).
- **Backup**: each download is logged; "Last backup" shown on Backup & data; app version shown there.
- **Month reopen**: Owner can reopen a closed month (logged).
- **Offline banner** when there is no signal.
- **Fixes**: tick boxes visible in dark mode; Back from a form opened on a customer page returns to that customer.
- Test: `tests/smoke_test.py` covers all of the above and now fails on console errors too. It uses the Chromium at `/opt/pw-browsers/chromium` or `CHROMIUM_PATH` when set.

## 7b. Version 2.5: self-hosted backend (replaces the Frappe plan in section 8)
- `server/app/main.py` (FastAPI), `schema.sql` (PostgreSQL: `users`, `docs` JSONB one row per record, `files`, `changes` audit feed), `rules.py` (same rules as the frontend, enforced server-side), `import_backup.py`, Dockerfile, `docker-compose.yml`, `nginx.conf`. Full guide: `INSTALL.md`.
- `app/adapter.js` implements `use('db'|'user'|'assets'|'downloads')` over `/api` + WebSocket, with a login overlay. It activates only on http(s) when no the hosted preview runtime exists, so the same `index.html` runs on the hosted preview, self-hosted, and in file:// preview.
- Users & access gains "Create a login" when self-hosted (`window.teja` present).
- Server numbering: on add to blocks/sales/adjustments the server assigns the number (unless `manualNo`), under a lock, with unique indexes per quarry.

## 7c. Versions 2.6–2.7: access management, password reset, email documents, neutral branding
- Self-hosted only (`window.teja` present): Home shows "Signed in as … · Change password · Sign out"; Users & access lists every login with **Reset password** and **Pause / Activate login** (Owner/Admin; the Owner's password only by the Owner), plus **Create a login**. API: `POST /api/password` (own), `POST /api/users/{id}` `{password|active|name}`.
- **Email documents**: Settings → "Email documents" (Owner/Admin): send-to addresses, from, SMTP (host, port, user, app password) or Resend API key. Secrets are stored in `config/email` and never returned to the browser (`GET /api/email/settings` only says whether a secret is set). When email is set up, every PDF button opens a **Submit** box: Download only / Email only / Email and download. `POST /api/email/send` sends the PDF, keeps a copy in `files`, and records the send in `changes`.
- Branding: product name "Quarry Management"; no company or place names in code, defaults or sample data. Old saved brand "TEJA Quarry" is shown as "Quarry Management"; the company name is whatever Settings holds.
- Developer signature (Harsh Jangid) is embedded: HTML meta/comment, `SIG`/`SIGK` constants used in PDF metadata and backup files, CSS variable, About card, and the API header `X-Built-By`.

## 8. Next steps (agreed direction)

Keep this frontend (same screens and flows) and move the backend to **Frappe / ERPNext** on the company server.

1. Create a Frappe custom app `teja_quarry` with one DocType per collection in section 3 (Quarry Block, Truck Loading + child table Loading Item, Customer Advance, Quarry Expense, Machine, Machine Maintenance, Store Movement, Quarry Worker, Attendance Day, Payroll Run, Permit, Daily Photo Log, Cash Entry). Map customers to ERPNext Customer, parts to Item if ERPNext stock is used.
2. Roles: Quarry Owner, Quarry Admin, Quarry Manager, Quarry Sales, Store Keeper, Quarry Finance. Use Frappe Workflow for Truck Loading (Draft → Pending Approval → Approved → Delivered / Rejected) and Expense approval. Server-side permission rules replace `can()`.
3. Naming series on the server for block and truck numbers (fixes the duplicate-number risk).
4. Write a small data adapter in the frontend with the same calls as section 6 (`collection().onSnapshot/add`, `doc().set/update/delete`) backed by Frappe REST (`/api/resource/...`) plus Socket.IO for live updates. Everything else in the app stays as it is.
5. Login page with Frappe session; serve `index.html` from the custom app (for example `/quarry`) as an installable web app.
6. Photos: upload to Frappe File, keep the phone-side shrinking.
7. Google Drive: Frappe's built-in nightly backup to Drive, plus a background job that copies each day's records, PDFs and photos into `Quarry Backup/YYYY/MM/YYYY-MM-DD/`.
8. Later: Amharic labels, offline queue for the quarry (save when signal returns).

## 9. Running locally

- Open `app/index.html` in a browser → preview mode (in memory).
- Or serve the project folder: `npx serve .` then open `/app/` at the shown address.
- Load sample data in preview: in the browser console run
  `fetch('../sample-data/sample-backup.json').then(r=>r.json()).then(b=>{Object.keys(b.data).forEach(c=>{if(S.raw[c])S.raw[c]=b.data[c]});S.company={...S.company,...b.settings};rescope();bump();render()})`
  (works when the project folder is served over http; the smoke test does the same).
- Test: `pip install playwright && python -m playwright install chromium && python tests/smoke_test.py`
