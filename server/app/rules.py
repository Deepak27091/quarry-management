"""Business rules enforced on the server. Mirrors the frontend's can() / LOCKP / closed-month / maker-checker logic."""
from datetime import date

ROLES = {"owner", "admin", "manager", "sales", "store", "finance"}
SHARED = {"quarries", "customers", "members", "requests", "log"}          # company-wide
COMPOSITE = {"attendance", "payrun", "periods"}                           # id = <quarry>_<key>
ADMIN_ONLY = {"members", "quarries", "config"}
LOCKP = {"sales", "expenses", "pay", "adjust"}                            # approve: finance/owner only
COLAREA = {"blocks": "blocks", "photos": "photos", "sales": "sales", "customers": "customers", "payments": "customers",
           "adjustments": "adjust", "expenses": "expenses", "machines": "machines", "maintenance": "machines",
           "parts": "store", "moves": "store", "employees": "att", "attendance": "att", "payrun": "pay",
           "cash": "cash", "periods": "cash", "requests": None, "log": None}
APPROVE_STATUS = {"approved", "passed", "paid", "rejected"}
TPL = {  # default ticks per role (same as frontend)
    "admin": {"blocks": "vx", "photos": "va", "sales": "vx", "customers": "vx", "royalty": "vaex", "adjust": "vx", "machines": "vaexo", "store": "vaexo", "expenses": "vx", "att": "vaex", "pay": "v", "cash": "v", "reports": "vxo"},
    "manager": {"blocks": "vaex", "photos": "va", "sales": "vax", "customers": "v", "royalty": "v", "adjust": "vax", "machines": "vaex", "store": "vx", "expenses": "vax", "att": "vae", "reports": "v"},
    "sales": {"blocks": "vx", "photos": "va", "sales": "vaex", "customers": "vaex", "royalty": "v", "adjust": "vax"},
    "store": {"store": "vaex", "machines": "v", "photos": "va"},
    "finance": {"blocks": "vxo", "photos": "v", "sales": "vepxo", "customers": "vaepxo", "royalty": "vaepxo", "adjust": "vapxo", "machines": "vxo", "store": "vxo", "expenses": "vaepxo", "att": "vaexo", "pay": "vaepxo", "cash": "vaepxo", "reports": "vxo"},
}


class Denied(Exception):
    pass


def role_of(user, member):
    if user["is_owner"]:
        return "owner"
    if not member or member.get("role") not in ROLES or member.get("active") is False:
        return None
    return member["role"]


def can(user, member, area, act="v"):
    r = role_of(user, member)
    if not r:
        return False
    if r == "owner":
        return True
    if area == "admin":
        return r == "admin"
    if act == "p" and area in LOCKP and r != "finance":
        return False
    perm = (member or {}).get("perm") or TPL.get(r, {})
    return act in str(perm.get(area, ""))


def quarry_allowed(user, member, quarry_id):
    if user["is_owner"] or quarry_id is None:
        return True
    qs = (member or {}).get("quarries") or []
    return not qs or quarry_id in qs


def quarry_of(collection, doc_id, data):
    if collection in SHARED:
        return None
    if collection in COMPOSITE:
        return data.get("_q") or ("main" if "_" not in doc_id else doc_id.split("_", 1)[0])
    return data.get("quarryId") or "main"


def date_of(collection, doc_id, data):
    """the record's business date, used for closed-month checks"""
    if collection == "payrun":
        return (data.get("_k") or doc_id.split("_")[-1]) + "-01"
    if collection == "attendance":
        return data.get("_k") or doc_id.split("_")[-1]
    return data.get("date") or data.get("passDate")


def check_write(user, member, collection, doc_id, before, after, op, closed_months):
    """Raise Denied if this write breaks a rule. before=None for a new record."""
    r = role_of(user, member)
    if not r:
        raise Denied("No access")
    if collection == "requests":
        if doc_id != user["id"]:
            raise Denied("You can only request access for yourself")
        return
    if collection == "log":
        return
    if collection in ADMIN_ONLY or collection == "config":
        if not can(user, member, "admin"):
            raise Denied("Only Owner or Admin can change this")
        return
    if r == "owner":
        return
    area = COLAREA.get(collection)
    if area is None:
        raise Denied("Unknown collection")
    qid = quarry_of(collection, doc_id, after or before or {})
    if not quarry_allowed(user, member, qid):
        raise Denied("You can’t work in this quarry")
    if op == "delete":
        raise Denied("Nothing is deleted")
    d = date_of(collection, doc_id, after or {})
    if d and str(d)[:7] in closed_months.get(qid or "main", set()) and collection != "periods":
        raise Denied("That month is closed")
    if before is None:
        if not can(user, member, area, "a"):
            raise Denied("You can’t add here")
        return
    # update of an existing record
    new_status, old_status = (after or {}).get("status"), (before or {}).get("status")
    if new_status != old_status and new_status in APPROVE_STATUS:
        if not can(user, member, area, "p"):
            raise Denied("Only Owner or Finance can approve, pass, pay or reject")
        if before.get("createdBy") == user["id"] and new_status != "rejected":
            raise Denied("You wrote this entry. Another approver must approve it")
        return
    if collection == "attendance" and can(user, member, "att", "a"):
        return
    if not can(user, member, area, "e"):
        raise Denied("You can’t change this")
    # operational records: only status / state / active style fields may change
    frozen = {"items", "subtotal", "total", "vatAmt", "amount", "base", "m3", "length", "width", "height", "qty", "rate", "price", "date", "customerId", "blockId", "no"}
    changed = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
    if collection not in ("members", "quarries", "attendance") and changed & frozen:
        raise Denied("Saved amounts and measures can’t be changed. Add a correction entry")


def next_number(existing, prefix, code, day):
    """highest number that day + 1, same format as the frontend (e.g. ALN-B261105-03)"""
    base = (code + "-" if code else "") + prefix + day[2:].replace("-", "") + "-"
    mx = 0
    for v in existing:
        if v and v.startswith(base):
            try:
                mx = max(mx, int(v[len(base):]))
            except ValueError:
                pass
    return f"{base}{mx + 1:02d}"


def today():
    return date.today().isoformat()
