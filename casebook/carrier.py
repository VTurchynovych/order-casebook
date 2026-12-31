"""Parse a bounded, fictional parcel scan export.

The carrier supplies a parcel reference, never a trusted order ID.
Resolve the parcel using the immutable case table before appending facts.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timezone

from . import store
from .model import Event, FORMAT, Invalid, code

HEADERS = ["parcel_ref", "scan_id", "scan", "occurred_at"]
MAPPING = {"LAB": "label_created", "PUP": "collected", "MOV": "in_transit",
           "EXC": "exception", "POD": "delivered"}
OFFSET = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([+-])([0-9]{2}):([0-9]{2})")


def timestamp(value: str) -> str:
    matched = OFFSET.fullmatch(value)
    if not matched:
        raise Invalid("Supply a local time with seconds and explicit offset")
    _, hh, mm = matched.groups()
    if int(mm) > 59 or int(hh) * 60 + int(mm) > 840 or value.endswith("-00:00"):
        raise Invalid("Unsupported UTC offset")
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone(timezone.utc).strftime(FORMAT)
    except (OverflowError, ValueError) as exc:
        raise Invalid("Invalid scan timestamp") from exc


def parse(data: bytes):
    if not isinstance(data, bytes) or len(data) > 524288:
        raise Invalid("Use up to 512 KiB of CSV data")
    try:
        records = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
        if next(records, None) != HEADERS:
            raise Invalid("Expected the sample scan header")
        rows = []
        for i, row in enumerate(records, 2):
            if len(row) != 4 or row[2] not in MAPPING:
                raise Invalid(f"Unexpected columns or scan code in record {i}")
            parcel, scan_id, scan, local_time = row
            rows.append((code(parcel), code(scan_id), MAPPING[scan], timestamp(local_time)))
            if len(rows) > 500:
                raise Invalid("At most 500 scans per batch")
    except (csv.Error, UnicodeError) as exc:
        raise Invalid("Unusable scan file") from exc
    if not rows:
        raise Invalid("The scan file is empty")
    return rows


def import_scans(db, data, *, preview=True):
    rows = parse(data)
    # A preview holds one local transaction, computes the diff, then rolls it back.
    with store.transaction(db, write=True, preview=preview):
        facts = []
        for parcel, scan_id, kind, at in rows:
            case = db.execute("SELECT order_id FROM cases WHERE parcel=?", (parcel,)).fetchone()
            if not case:
                raise Invalid("Unmatched parcel. No scans were saved.")
            facts.append(Event.load(dict(order=case[0], parcel=parcel, source="carrier",
                                         event_id=scan_id, kind=kind, at=at)))
        orders = sorted({fact.order for fact in facts})

        def summaries():
            keys = ("revision", "decision", "reason")
            return {order: {k: case[k] for k in keys}
                    for order in orders for case in (store.read_case(db, order),)}

        before = summaries()
        result = store.append(db, facts)
        return {"mode": "preview" if preview else "committed", **result,
                "before": before, "after": summaries()}
