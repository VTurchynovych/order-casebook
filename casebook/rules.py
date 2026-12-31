"""Pure decision policy. Events describe one order and one parcel at a time."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from .model import Event, Invalid

POLICY = "dispatch-1"
# These phrases are deliberately conservative. There is no sending adapter.
DRAFTS = {
    "collected": (
        "The carrier has confirmed collection of your parcel. I don’t yet have a confirmed delivery time.",
        "Przewoźnik potwierdził odbiór przesyłki. Nie mam jeszcze potwierdzonej daty doręczenia.",
    ),
    "in_transit": (
        "The carrier has recorded your parcel in transit. I don’t yet have a confirmed delivery time.",
        "Według ostatniego skanu przewoźnika przesyłka jest w drodze. Nie mam jeszcze potwierdzonej daty doręczenia.",
    ),
    "delivered": (
        "The carrier has recorded a delivery scan. Could you confirm whether the parcel reached you?",
        "Przewoźnik odnotował doręczenie. Czy możesz potwierdzić, że przesyłka do Ciebie dotarła?",
    ),
}


@dataclass(frozen=True, slots=True)
class Finding:
    reason: str
    decision: str
    owner: str
    evidence: tuple[str, ...]
    allowed: tuple[str, ...]
    draft: tuple[str, str] | None

    def dump(self) -> dict:
        return asdict(self)


def ordered(events: list[Event]) -> list[Event]:
    return sorted(events, key=lambda x: (x.at, x.source, x.event_id))


def assess(events: list[Event]) -> Finding:
    if not events or len({(e.order, e.parcel) for e in events}) != 1:
        raise Invalid("Review a single non-empty parcel history")
    if len({e.key for e in events}) != len(events):
        raise Invalid("Deduplicate before evaluating")
    stream = ordered(events)

    def last(*kinds):
        return next((e for e in reversed(stream) if e.kind in kinds), None)

    def finding(reason, decision, owner, *items, claim=None):
        keys = tuple(dict.fromkeys(f"{e.source}/{e.event_id}" for e in items if e))
        return Finding(reason, decision, owner, keys, (claim,) if claim else (), DRAFTS.get(claim))

    opened = [e for e in stream if e.kind == "order_opened"]
    if len(opened) != 1 or any(e.at < opened[0].at for e in stream):
        return finding("chronology", "hold", "operations", *opened, stream[0])
    shipment = {"collected", "in_transit", "delivered", "exception"}
    actual = [e for e in stream if e.kind in shipment]
    # Two distinct scans at one instant cannot be ordered using event IDs.
    for a, b in zip(actual, actual[1:]):
        if a.at == b.at and a.kind != b.kind:
            return finding("simultaneous", "hold", "operations", a, b)

    void = last("voided")
    delivered = last("delivered")
    disputed = last("receipt_disputed")
    received = last("receipt_confirmed")
    active = last("collected", "in_transit", "exception")
    label = last("label_created")
    shipped = last("marked_shipped")
    released = last("released")
    inquiry = last("where_is_it")
    if void:
        if actual or released or received or shipped or disputed:
            return finding("void_with_activity", "hold", "operations", void, last(
                "collected", "in_transit", "exception", "delivered", "released",
                "receipt_confirmed", "marked_shipped", "receipt_disputed"))
        return finding("void", "closed", "store", void)
    first_delivery = next((e for e in actual if e.kind == "delivered"), None)
    if first_delivery and active and active.at > first_delivery.at:
        return finding("reversal", "hold", "carrier", first_delivery, active)
    first_transit = next((e for e in actual if e.kind == "in_transit"), None)
    collection = last("collected")
    if first_transit and collection and collection.at > first_transit.at:
        return finding("regression", "hold", "carrier", first_transit, collection)
    if disputed and (not received or disputed.at >= received.at):
        return finding("dispute", "hold", "support", delivered, disputed)
    if received:
        if (inquiry and inquiry.at >= received.at) or not delivered or delivered.at > received.at:
            return finding("receipt_mismatch", "hold", "support", received, delivered, inquiry)
        return finding("resolved", "closed", "support", delivered, received)
    if delivered:
        return finding("delivery_scan", "review", "support", delivered, claim="delivered")
    if active:
        if active.kind == "exception":
            return finding("exception", "hold", "carrier", active)
        if active.kind == "in_transit":
            return finding("transit", "review", "support", active, claim="in_transit")
        return finding("collection", "review", "support", active, claim="collected")
    if shipped or released:
        return finding("unconfirmed", "hold", "warehouse", shipped, released, label)
    if label:
        return finding("label_only", "hold", "warehouse", label)
    return finding("packing", "hold", "warehouse", last("packed", "order_opened"))
