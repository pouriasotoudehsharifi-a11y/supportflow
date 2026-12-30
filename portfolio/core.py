"""Persistence, authentication and recoverable outbound delivery."""

import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from fastapi import Header, HTTPException
from . import config

DB = Path(os.getenv("PORTFOLIO_DB", "portfolio.sqlite3"))


@contextmanager
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB, timeout=15)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS proposals (
          id TEXT PRIMARY KEY, tenant TEXT NOT NULL, kind TEXT NOT NULL,
          payload TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 0,
          state TEXT NOT NULL DEFAULT 'pending', remote_id TEXT);
        CREATE TABLE IF NOT EXISTS audit (
          id INTEGER PRIMARY KEY, proposal TEXT, tenant TEXT, event TEXT, at TEXT);
        """)
        from . import domain

        domain.init(c)


def tenant(authorization: str = Header(default="")) -> str:
    keys = json.loads(
        os.getenv("TENANT_KEYS", '{"demo-acme":"acme","demo-north":"north"}')
    )
    if not isinstance(authorization, str) or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Bearer authentication required")
    token = authorization[7:]
    for key, value in keys.items():
        if secrets.compare_digest(token.encode("utf-8"), key.encode("utf-8")):
            return value
    raise HTTPException(401, "Valid tenant bearer token required")


def log(c, pid, owner, event):
    c.execute(
        "INSERT INTO audit(proposal,tenant,event,at) VALUES(?,?,?,?)",
        (pid, owner, event, datetime.now(timezone.utc).isoformat()),
    )


def save(owner, kind, payload):
    pid = str(uuid4())
    with connect() as c:
        c.execute(
            "INSERT INTO proposals(id,tenant,kind,payload) VALUES(?,?,?,?)",
            (pid, owner, kind, json.dumps(payload, ensure_ascii=False)),
        )
        log(c, pid, owner, "created")
    return get(owner, pid)


def get(owner, pid):
    with connect() as c:
        row = c.execute(
            "SELECT * FROM proposals WHERE id=? AND tenant=?", (pid, owner)
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Proposal not found")
    result = dict(row)
    result["payload"] = json.loads(result["payload"])
    return result


def approve(owner, pid):
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT * FROM proposals WHERE id=? AND tenant=?", (pid, owner)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Proposal not found")
        item = dict(row)
        payload = json.loads(item["payload"])
        if payload.get("blockers") or (
            item["kind"] == "shelf" and not payload.get("copy")
        ):
            raise HTTPException(409, "Resolve blockers and review product copy first")
        if item["state"] != "pending":
            raise HTTPException(409, "Only pending proposals can be approved")
        c.execute(
            "UPDATE proposals SET approved=1 WHERE id=? AND tenant=?", (pid, owner)
        )
        log(c, pid, owner, "approved")
    return get(owner, pid)


def send(owner, pid, connector):
    # Claim atomically, then release the DB lock before network I/O.
    with connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute(
            "SELECT * FROM proposals WHERE id=? AND tenant=?", (pid, owner)
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Proposal not found")
        item = dict(row)
        if item["state"] == "sent":
            return get(owner, pid)
        if item["state"] in ("sending", "uncertain"):
            raise HTTPException(
                409,
                "Check remote system before reconciliation; automatic retry blocked",
            )
        if not item["approved"]:
            raise HTTPException(409, "Approval required")
        c.execute("UPDATE proposals SET state='sending' WHERE id=?", (pid,))
        log(c, pid, owner, "delivery_started")
    try:
        remote = connector(json.loads(item["payload"]), pid)
        if not isinstance(remote, str) or not remote:
            raise ValueError("Connector returned no receipt")
    except Exception:
        # Timeout could mean the remote mutation succeeded. Never blindly retry.
        with connect() as c:
            c.execute("UPDATE proposals SET state='uncertain' WHERE id=?", (pid,))
            log(c, pid, owner, "remote_outcome_uncertain")
        raise HTTPException(
            502, "Delivery uncertain; inspect remote system and reconcile"
        )
    with connect() as c:
        c.execute(
            "UPDATE proposals SET state='sent',remote_id=? WHERE id=? AND state='sending'",
            (remote, pid),
        )
        log(c, pid, owner, "delivered")
    return get(owner, pid)


def get_operation_tenant(pid):
    # Only internal connector code calls this; public API always filters the owner.
    with connect() as c:
        row = c.execute("SELECT tenant FROM proposals WHERE id=?", (pid,)).fetchone()
    if not row:
        raise ValueError("Unknown outbound operation")
    return row["tenant"]


def revise(owner, pid, payload, event):
    """One checked path for editable proposals; all edits invalidate approval."""
    with connect() as c:
        result = c.execute(
            "UPDATE proposals SET payload=?,approved=0 WHERE id=? AND tenant=? AND state='pending'",
            (json.dumps(payload, ensure_ascii=False), pid, owner),
        )
        if result.rowcount != 1:
            raise HTTPException(409, "Proposal is no longer editable")
        log(c, pid, owner, event)
    return get(owner, pid)
