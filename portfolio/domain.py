"""Working local service desk and catalogue: persistent domain records, not fake receipts."""

import json
from datetime import datetime, timezone
from uuid import uuid4
from . import core


def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS runbooks (
      id TEXT NOT NULL, tenant TEXT NOT NULL, topic TEXT NOT NULL, date TEXT NOT NULL,
      title TEXT NOT NULL, text TEXT NOT NULL, PRIMARY KEY(tenant,id));
    CREATE TABLE IF NOT EXISTS service_status (
      tenant TEXT NOT NULL, service TEXT NOT NULL, status TEXT NOT NULL,
      PRIMARY KEY(tenant,service));
    CREATE TABLE IF NOT EXISTS tickets (
      id TEXT PRIMARY KEY, tenant TEXT NOT NULL, operation TEXT UNIQUE NOT NULL,
      summary TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS products (
      id TEXT PRIMARY KEY, tenant TEXT NOT NULL, sku TEXT NOT NULL, payload TEXT NOT NULL,
      revision INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL,
      UNIQUE(tenant,sku));
    CREATE TABLE IF NOT EXISTS product_operations (
      operation TEXT PRIMARY KEY, product_id TEXT NOT NULL);
    """)
    # Seed each new DB only once, so editing/removing seed documents persists.
    c.execute("CREATE TABLE IF NOT EXISTS seed_flags(name TEXT PRIMARY KEY)")
    if not c.execute("SELECT 1 FROM seed_flags WHERE name='demo-v1'").fetchone():
        from .support import DOCS, STATUS

        c.executemany(
            "INSERT OR IGNORE INTO runbooks VALUES(?,?,?,?,?,?)",
            [
                (d["id"], d["tenant"], d["topic"], d["date"], d["title"], d["text"])
                for d in DOCS
            ],
        )
        c.executemany(
            "INSERT OR IGNORE INTO service_status VALUES(?,?,?)",
            [
                (tenant, service, status)
                for tenant, services in STATUS.items()
                for service, status in services.items()
            ],
        )
        c.execute("INSERT INTO seed_flags VALUES('demo-v1')")


def books(owner):
    with core.connect() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT * FROM runbooks WHERE tenant=? ORDER BY date DESC", (owner,)
            )
        ]


def put_book(owner, data):
    with core.connect() as c:
        c.execute(
            """INSERT INTO runbooks VALUES(?,?,?,?,?,?) ON CONFLICT(tenant,id)
          DO UPDATE SET topic=excluded.topic,date=excluded.date,title=excluded.title,text=excluded.text""",
            (
                data["id"],
                owner,
                data["topic"],
                data["date"],
                data["title"],
                data["text"],
            ),
        )
        core.log(c, data["id"], owner, "runbook_saved")
    return {"ok": True, "id": data["id"]}


def statuses(owner):
    with core.connect() as c:
        return {
            r["service"]: r["status"]
            for r in c.execute(
                "SELECT service,status FROM service_status WHERE tenant=?", (owner,)
            )
        }


def put_status(owner, service, status):
    with core.connect() as c:
        c.execute(
            "INSERT INTO service_status VALUES(?,?,?) ON CONFLICT(tenant,service) DO UPDATE SET status=excluded.status",
            (owner, service, status),
        )
        core.log(c, service, owner, "service_status_" + status)
    return statuses(owner)


def create_ticket(owner, payload, operation):
    with core.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        old = c.execute(
            "SELECT id FROM tickets WHERE operation=? AND tenant=?", (operation, owner)
        ).fetchone()
        if old:
            return old["id"]
        ticket = "LOCAL-JIRA-" + str(uuid4())[:8].upper()
        c.execute(
            "INSERT INTO tickets VALUES(?,?,?,?,?,?)",
            (
                ticket,
                owner,
                operation,
                payload["summary"],
                json.dumps(payload, ensure_ascii=False),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
    return ticket


def upsert_product(owner, payload, operation):
    with core.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        old = c.execute(
            """SELECT p.id FROM products p JOIN product_operations o ON o.product_id=p.id
                         WHERE o.operation=? AND p.tenant=?""",
            (operation, owner),
        ).fetchone()
        if old:
            return old["id"]
        row = c.execute(
            "SELECT id FROM products WHERE tenant=? AND sku=?", (owner, payload["sku"])
        ).fetchone()
        product = row["id"] if row else "LOCAL-SHOPIFY-" + str(uuid4())[:8].upper()
        # Keep the catalogue compact: images stay in the reviewed proposal and only counts are copied.
        stored = {
            **payload,
            "images": [],
            "image_count": len(payload.get("images", [])),
            "status": "DRAFT",
        }
        c.execute(
            """INSERT INTO products(id,tenant,sku,payload,updated_at) VALUES(?,?,?,?,?)
           ON CONFLICT(tenant,sku) DO UPDATE SET payload=excluded.payload,revision=products.revision+1,
           updated_at=excluded.updated_at""",
            (
                product,
                owner,
                payload["sku"],
                json.dumps(stored, ensure_ascii=False),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        c.execute("INSERT INTO product_operations VALUES(?,?)", (operation, product))
    return product


def records(owner, kind):
    table = "tickets" if kind == "support" else "products"
    with core.connect() as c:
        rows = c.execute(
            "SELECT * FROM " + table + " WHERE tenant=? ORDER BY rowid DESC LIMIT 200",
            (owner,),
        ).fetchall()
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]
