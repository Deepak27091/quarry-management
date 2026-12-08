"""Load an in-app backup (Download full backup JSON) into the server database. Safe to run twice: existing ids are kept.
   python server/import_backup.py Quarry-backup-2026-11-05.json   (reads DATABASE_URL from the environment)"""
import asyncio, json, os, sys
import asyncpg
sys.path.insert(0, os.path.dirname(__file__))
from app import rules

async def main(path):
    b = json.load(open(path))
    assert b.get("app") == "teja-quarry", "not a TEJA backup file"
    c = await asyncpg.connect(os.environ.get("DATABASE_URL", "postgresql://teja:teja@localhost:5432/teja"))
    await c.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")
    n = 0
    for col, recs in b["data"].items():
        if col in ("members", "requests"):
            continue  # logins are created on the server; set access again in Users & access
        for r in recs:
            rid = r.get("id")
            if not rid:
                continue
            data = {k: v for k, v in r.items() if k != "id"}
            res = await c.execute("INSERT INTO docs(collection,id,quarry_id,data) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING",
                                  col, rid, rules.quarry_of(col, rid, data), data)
            n += res.endswith("1")
    if b.get("settings"):
        await c.execute("INSERT INTO docs(collection,id,quarry_id,data) VALUES('config','app',NULL,$1) ON CONFLICT (collection,id) DO UPDATE SET data=$1", b["settings"])
    print(f"imported {n} records")
    await c.close()

asyncio.run(main(sys.argv[1]))
