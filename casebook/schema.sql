PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 4000;

CREATE TABLE IF NOT EXISTS cases (
    order_id TEXT PRIMARY KEY,
    parcel TEXT UNIQUE NOT NULL,
    sku TEXT NOT NULL,
    qty INTEGER NOT NULL CHECK(qty BETWEEN 1 AND 9999),
    item TEXT NOT NULL,
    UNIQUE(order_id, parcel)
) STRICT;

CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL,
    parcel TEXT NOT NULL,
    source TEXT NOT NULL,
    event_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    happened TEXT NOT NULL,
    UNIQUE(source, event_id),
    FOREIGN KEY(order_id, parcel) REFERENCES cases(order_id, parcel)
) STRICT;

CREATE INDEX IF NOT EXISTS by_order ON events(order_id, happened, source, event_id);

CREATE TABLE IF NOT EXISTS reviews (
    seq INTEGER PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES cases(order_id),
    revision INTEGER NOT NULL CHECK (revision > 0),
    policy TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('reviewed','escalated')),
    reason TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE(order_id, revision, policy)
) STRICT;

CREATE TRIGGER IF NOT EXISTS immutable_case_update BEFORE UPDATE ON cases
BEGIN SELECT RAISE(ABORT, 'case metadata is immutable'); END;
CREATE TRIGGER IF NOT EXISTS immutable_case_delete BEFORE DELETE ON cases
BEGIN SELECT RAISE(ABORT, 'case metadata is immutable'); END;
CREATE TRIGGER IF NOT EXISTS immutable_event_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'event is immutable'); END;
CREATE TRIGGER IF NOT EXISTS immutable_event_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'event is immutable'); END;
CREATE TRIGGER IF NOT EXISTS immutable_review_update BEFORE UPDATE ON reviews
BEGIN SELECT RAISE(ABORT, 'review is immutable'); END;
CREATE TRIGGER IF NOT EXISTS immutable_review_delete BEFORE DELETE ON reviews
BEGIN SELECT RAISE(ABORT, 'review is immutable'); END;
