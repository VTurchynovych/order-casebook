"""Validate typed fulfilment facts before opening a database transaction."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import re
from typing import Any

# Incoming content can never decide which source is trusted for a claim.
SOURCES = {
    "order_opened": "store",
    "marked_shipped": "store",
    "voided": "store",
    "packed": "warehouse",
    "released": "warehouse",
    "label_created": "carrier",
    "collected": "carrier",
    "delivered": "carrier",
    "exception": "carrier",
    "in_transit": "carrier",
    "where_is_it": "support",
    "receipt_disputed": "support",
    "receipt_confirmed": "support",
}
IDENTIFIER = re.compile(r"[A-Z0-9][A-Z0-9-]{0,45}")
FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class Invalid(ValueError):
    """The input is outside the public contract."""


class Conflict(ValueError):
    """An event identity or review has already changed."""


def parse_utc(value: str) -> datetime:
    if not isinstance(value, str) or len(value) != 20:
        raise Invalid("Use UTC at whole seconds with a trailing Z")
    try:
        dt = datetime.strptime(value, FORMAT).replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise Invalid("Invalid UTC timestamp") from exc
    if dt.strftime(FORMAT) != value:
        raise Invalid("Timestamp must use canonical UTC format")
    return dt


def code(value: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise Invalid("Use a bounded uppercase identifier")
    return value


def exact(value: Any, keys: set[str]) -> None:
    if not isinstance(value, dict) or set(value) != keys:
        raise Invalid("Unexpected or missing fields")


def json_text(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def parse_json(raw: bytes) -> Any:
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise Invalid("Duplicate JSON field")
            result[k] = v
        return result

    def reject_constant(_):
        raise Invalid("Non-finite number")

    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject_constant)
    except (RecursionError, UnicodeError, json.JSONDecodeError) as exc:
        raise Invalid("Unusable JSON") from exc


@dataclass(frozen=True, slots=True)
class Event:
    order: str
    event_id: str
    kind: str
    source: str
    at: str
    parcel: str

    @classmethod
    def load(cls, row: dict) -> Event:
        exact(row, set(cls.__annotations__))
        item = cls(**row)
        for part in (item.order, item.event_id, item.parcel):
            code(part)
        if not isinstance(item.kind, str) or item.kind not in SOURCES:
            raise Invalid("Unknown fact")
        if item.source != SOURCES[item.kind]:
            raise Invalid("Fact attributed to the wrong source")
        parse_utc(item.at)
        return item

    def dump(self) -> dict:
        return asdict(self)

    @property
    def key(self) -> tuple[str, str]:
        return self.source, self.event_id
