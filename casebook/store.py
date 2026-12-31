"""A local event journal. Every write is one transaction."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from .model import Event, Conflict, Invalid, code, exact
from .rules import POLICY, assess

ROOT = Path(__file__).resolve().parent


@contextmanager
def session(path):
    conn = sqlite3.connect(path, timeout=4, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA recursive_triggers = ON")
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn, *, write=False, preview=False):
    conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        if preview:
            conn.rollback()
        else:
            conn.commit()
    except BaseException:
        conn.rollback()
        raise


def setup(conn):
    conn.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))


def register(conn, item):
    exact(item, {"order", "parcel", "sku", "qty", "item"})
    if type(item["qty"]) is not int or not 1 <= item["qty"] <= 9999:
        raise Invalid("Invalid quantity")
    if item["item"] not in ("notebook", "pen", "folder", "calendar", "tape"):
        raise Invalid("Unknown sample item")
    values = (code(item["order"]), code(item["parcel"]), code(item["sku"]),
              item["qty"], item["item"])
    row = conn.execute("SELECT * FROM cases WHERE order_id=? OR parcel=?", values[:2]).fetchone()
    if row:
        if tuple(row) != values:
            raise Conflict("Order and parcel must keep their original binding")
        return
    conn.execute("INSERT INTO cases VALUES(?, ?, ?, ?, ?)", values)


def append(conn, events):
    added = skipped = 0
    for event in events:
        row = conn.execute(
            "SELECT order_id, parcel, kind, happened FROM events WHERE source=? AND event_id=?",
            event.key).fetchone()
        payload = event.order, event.parcel, event.kind, event.at
        if row:
            if tuple(row) != payload:
                raise Conflict("A source reused an event ID with different facts")
            skipped += 1
            continue
        try:
            conn.execute(
                "INSERT INTO events(order_id,parcel,kind,happened,source,event_id) VALUES(?,?,?,?,?,?)",
                (*payload, *event.key))
        except sqlite3.IntegrityError as exc:
            raise Invalid("Unknown order or parcel mismatch") from exc
        added += 1
    return {"added": added, "replayed": skipped}


def batch(conn, rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 500:
        raise Invalid("Provide between one and 500 events")
    events = [Event.load(row) for row in rows]
    with transaction(conn, write=True):
        return append(conn, events)


def seed(conn, data):
    if not isinstance(data, list) or not 1 <= len(data) <= 100:
        raise Invalid("Expected one to 100 sample orders")
    with transaction(conn, write=True):
        for item in data:
            exact(item, {"case", "events"})
            register(conn, item["case"])
            raw = item["events"]
            if not isinstance(raw, list) or not 1 <= len(raw) <= 100:
                raise Invalid("Fixtures require an event history")
            facts = [Event.load(row) for row in raw]
            if any(row.order != item["case"]["order"] for row in facts):
                raise Invalid("Cross-case seed")
            append(conn, facts)


def find_events(conn, order):
    rows = conn.execute(
        """SELECT order_id AS 'order', event_id, kind, source, happened AS at, parcel
           FROM events WHERE order_id=? ORDER BY happened,source,event_id""", (code(order),))
    return [Event.load(dict(row)) for row in rows]


def read_case(conn, order):
    """Build a snapshot inside the caller’s transaction."""
    if not conn.in_transaction:
        raise RuntimeError("Read a case inside a transaction")
    row = conn.execute("SELECT * FROM cases WHERE order_id=?", (code(order),)).fetchone()
    if not row:
        raise LookupError("Unknown order")
    facts = find_events(conn, order)
    finding = assess(facts)
    # A revision is local to this append-only history and this database.
    history = [dict(a) for a in conn.execute(
        """SELECT revision,policy,action,reason,created FROM reviews
           WHERE order_id=? ORDER BY seq""", (order,))]
    current = next((h for h in history if h["revision"] == len(facts)
                    and h["policy"] == POLICY), None)
    return {
        **dict(row), "revision": len(facts), "policy": POLICY,
        "events": [e.dump() for e in facts],
        **finding.dump(), "reviews": history, "current": current,
    }


def snapshot(conn, order):
    with transaction(conn):
        return read_case(conn, order)


def queue(conn):
    with transaction(conn):
        return [read_case(conn, r[0]) for r in conn.execute("SELECT order_id FROM cases ORDER BY order_id")]


def require_current(item, revision, policy):
    if type(revision) is not int or not isinstance(policy, str):
        raise Invalid("Expected integer revision and policy")
    if revision != item["revision"] or policy != POLICY:
        raise Conflict("History or policy changed. Refresh the case.")


def add_fact(conn, order, row, revision, policy):
    event = Event.load(row)
    if event.order != code(order):
        raise Invalid("Wrong order")
    with transaction(conn, write=True):
        current = read_case(conn, order)
        require_current(current, revision, policy)
        result = append(conn, [event])
        return {**result, "case": read_case(conn, order)}


def record(conn, order, revision, policy, action):
    with transaction(conn, write=True):
        item = read_case(conn, order)
        require_current(item, revision, policy)
        allowed = {"hold": "escalated", "review": "reviewed"}.get(item["decision"])
        if not allowed or action != allowed:
            raise Invalid("Action unavailable for this decision")
        if not item["current"]:
            conn.execute(
                "INSERT INTO reviews(order_id,revision,policy,action,reason) VALUES(?,?,?,?,?)",
                (order, revision, policy, action, item["reason"]))
        return read_case(conn, order)
