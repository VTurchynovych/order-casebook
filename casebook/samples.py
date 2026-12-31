"""Generate the same fictional store in every environment."""
from datetime import datetime, timedelta, timezone
from .model import Event, FORMAT, SOURCES, Invalid, json_text
from .store import queue

PRODUCTS = {
    "notebook": "A5-MOSS", "pen": "INK-02", "folder": "FOLIO-6",
    "calendar": "DESK-26", "tape": "ROLL-4",
}

# Minute offsets are event times, never the assumed arrival order.
HISTORIES = (
    ("notebook", 2, [(8, "packed"), (17, "label_created"), (18, "marked_shipped"), (74, "where_is_it")]),
    ("pen", 1, [(13, "packed"), (15, "label_created"), (32, "released"),
                (61, "collected"), (69, "where_is_it")]),
    ("folder", 3, [(3, "label_created"), (8, "released"), (17, "collected"),
                   (43, "delivered"), (55, "receipt_disputed")]),
    ("calendar", 1, [(9, "packed"), (17, "label_created"), (44, "collected"),
                     (53, "in_transit"), (73, "where_is_it")]),
    ("tape", 4, [(22, "packed"), (25, "label_created"), (50, "where_is_it")]),
    ("notebook", 1, [(3, "packed"), (10, "label_created"), (29, "collected"),
                     (64, "delivered"), (70, "receipt_confirmed")]),
    ("folder", 2, [(12, "packed"), (17, "released"), (22, "collected"),
                   (51, "exception"), (69, "where_is_it")]),
    ("pen", 1, [(10, "packed"), (17, "label_created"), (33, "collected"),
                (50, "where_is_it"), (75, "delivered")]),
    ("notebook", 5, [(5, "packed"), (11, "label_created"), (19, "voided")]),
    ("calendar", 1, [(21, "packed"), (33, "released"), (42, "voided"), (48, "collected")]),
    ("tape", 2, [(3, "packed"), (15, "label_created"), (24, "collected"),
                 (66, "delivered"), (66, "exception")]),
    ("folder", 1, [(9, "packed"), (30, "where_is_it")]),
)


def build():
    rows = []
    anchor = datetime(2026, 6, 17, 7, 0, tzinfo=timezone.utc)
    for i, (name, qty, times) in enumerate(HISTORIES):
        order = f"BK-{4101+i}"
        parcel = f"PK-{731+i}"
        item = {"order": order, "parcel": parcel, "sku": PRODUCTS[name], "qty": qty, "item": name}
        events = []
        for j, (minute, kind) in enumerate([(0, "order_opened"), *times]):
            at = (anchor + timedelta(minutes=minute+4*i)).strftime(FORMAT)
            events.append(Event(order, f"E-{4101+i}-{j:02}", kind, SOURCES[kind], at, parcel).dump())
        rows.append({"case": item, "events": events})
    return rows


# The browser can only append the scripted next step. There is no live connector.
FOLLOW_UP = {
    "unconfirmed": "collected", "label_only": "collected", "packing": "label_created",
    "collection": "in_transit", "transit": "delivered", "delivery_scan": "receipt_confirmed",
    "exception": "in_transit",
}


def next_event(item):
    kind = FOLLOW_UP.get(item["reason"])
    if not kind:
        raise Invalid("No scripted step for this finding")
    last = datetime.strptime(item["events"][-1]["at"], FORMAT)
    at = (last + timedelta(minutes=9)).strftime(FORMAT)
    return Event(item["order_id"], f'DEMO-{item["order_id"]}-{item["revision"]}',
                 kind, SOURCES[kind], at, item["parcel"]).dump()


def describe(item):
    if item["reason"] in FOLLOW_UP:
        return {**item, "next": next_event(item)["kind"]}
    return {**item, "next": None}


def public_data(conn):
    return {"cases": [describe(row) for row in queue(conn)]}
