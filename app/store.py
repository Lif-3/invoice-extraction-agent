"""SQLite: processed invoices, used for duplicate checks and the review queue."""
import json
import os
import sqlite3
from contextlib import contextmanager

SCHEMA = """CREATE TABLE IF NOT EXISTS invoices (id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP, vendor TEXT, number TEXT, status TEXT, data TEXT NOT NULL);"""


@contextmanager
def connect():
    path = os.getenv("DATABASE_PATH", "data/invoices.db")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _key(vendor: str) -> str:
    return " ".join(vendor.lower().split())


def seen(vendor: str, number: str) -> int | None:
    with connect() as c:
        row = c.execute("SELECT id FROM invoices WHERE vendor=? AND lower(number)=lower(?) AND status!='rejected'",
                        (_key(vendor), number)).fetchone()
        return row["id"] if row else None


def add(result: dict) -> int:
    inv = result["invoice"]
    with connect() as c:
        return c.execute("INSERT INTO invoices (vendor, number, status, data) VALUES (?,?,?,?)",
                         (_key(inv["vendor_name"]), inv["invoice_number"], result["status"], json.dumps(result))).lastrowid


def all_(status: str | None = None) -> list[dict]:
    with connect() as c:
        q, args = "SELECT id, status, data FROM invoices", ()
        if status:
            q, args = q + " WHERE status=?", (status,)
        return [dict(json.loads(r["data"]), id=r["id"], status=r["status"]) for r in c.execute(q + " ORDER BY id DESC", args)]


def set_status(iid: int, status: str) -> bool:
    with connect() as c:
        return c.execute("UPDATE invoices SET status=? WHERE id=?", (status, iid)).rowcount == 1


def get(iid: int) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT id, status, data FROM invoices WHERE id=?", (iid,)).fetchone()
        return dict(json.loads(r["data"]), id=r["id"], status=r["status"]) if r else None
