import csv
import itertools
from datetime import datetime, timedelta, timezone
from pathlib import Path
import random
import unittest

from casebook.model import Event, FORMAT, SOURCES, Invalid, parse_json
from casebook.rules import assess
from casebook.samples import build

ROOT = Path(__file__).resolve().parents[1]


def events(*names, offsets=None):
    anchor = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result = []
    for i, kind in enumerate(names):
        wall = anchor + timedelta(seconds=offsets[i] if offsets else i)
        result.append(Event("A", f"E-{i}", kind, SOURCES[kind], wall.strftime(FORMAT), "P"))
    return result


class Policy(unittest.TestCase):
    def test_independent_manifest(self):
        with (ROOT / "examples/decisions.csv").open(newline="", encoding="utf-8") as file:
            table = list(csv.DictReader(file))
        self.assertEqual(len(table), 12)
        for data, truth in zip(build(), table, strict=True):
            finding = assess([Event.load(row) for row in data["events"]])
            with self.subTest(order=truth["order"]):
                self.assertEqual(data["case"]["order"], truth["order"])
                self.assertEqual(finding.reason, truth["reason"])
                self.assertEqual(finding.decision, truth["decision"])
                self.assertEqual(finding.draft is not None, truth["may_offer_draft"] == "yes")
                self.assertEqual(bool(finding.allowed), bool(finding.draft))
                self.assertTrue(finding.evidence)

    def test_all_120_arrival_sequences(self):
        items = events("order_opened", "packed", "collected", "in_transit", "delivered")
        for perm in itertools.permutations(items):
            reply = assess(list(perm))
            self.assertEqual(reply.allowed, ("delivered",))
            self.assertEqual(reply.evidence, ("carrier/E-4",))

    def test_no_physical_scan_cannot_support_a_reply(self):
        pool = ["packed", "released", "marked_shipped", "where_is_it", "label_created"]
        for size in range(6):
            for subset in itertools.permutations(pool, size):
                result = assess(events("order_opened", *subset))
                self.assertEqual(result.decision, "hold")
                self.assertFalse(result.allowed)
                self.assertIsNone(result.draft)

    def test_permutation_and_support_invariants(self):
        rng = random.Random(919)
        kinds = sorted(set(SOURCES) - {"order_opened"})
        for _ in range(500):
            facts = events("order_opened", *rng.choices(kinds, k=rng.randrange(1, 14)))
            result = assess(facts)
            refs = {f"{x.source}/{x.event_id}": x for x in facts}
            self.assertTrue(set(result.evidence) <= refs.keys())
            if result.decision == "review":
                self.assertEqual(len(result.allowed), 1)
                self.assertEqual(len(result.evidence), 1)
                fact = refs[result.evidence[0]]
                self.assertEqual((fact.source, fact.kind), ("carrier", result.allowed[0]))
                self.assertNotIn("voided", [x.kind for x in facts])
            else:
                self.assertFalse(result.allowed)
                self.assertIsNone(result.draft)
            rng.shuffle(facts)
            self.assertEqual(result, assess(facts))

    def test_exception_can_clear_but_a_collection_after_transit_is_suspicious(self):
        facts = events("order_opened", "in_transit", "exception", "collected")
        self.assertEqual(assess(facts).reason, "regression")
        self.assertEqual(assess(facts[:3]).reason, "exception")
        self.assertEqual(assess(events("order_opened", "exception", "in_transit")).reason, "transit")

    def test_delivery_never_guarantees_receipt(self):
        result = assess(events("order_opened", "delivered"))
        self.assertEqual(result.decision, "review")
        self.assertIn("confirm", result.draft[0])
        self.assertIn("potwierdzić", result.draft[1])

    def test_review_only_when_holds_are_clear(self):
        rows = [
            ("dispute", ["delivered", "receipt_disputed"]),
            ("receipt_mismatch", ["receipt_confirmed", "delivered"]),
            ("receipt_mismatch", ["delivered", "receipt_confirmed", "where_is_it"]),
            ("void_with_activity", ["released", "voided"]),
            ("void_with_activity", ["voided", "marked_shipped"]),
            ("reversal", ["delivered", "in_transit", "delivered"]),
            ("reversal", ["delivered", "exception"]),
        ]
        for reason, history in rows:
            with self.subTest(reason=reason):
                result = assess(events("order_opened", *history))
                self.assertEqual((result.decision, result.reason, result.draft), ("hold", reason, None))

    def test_receipt_can_resolve_a_dispute(self):
        kinds = ("order_opened", "delivered", "receipt_disputed", "receipt_confirmed")
        self.assertEqual(assess(events(*kinds)).decision, "closed")
        self.assertEqual(assess(events(*kinds, offsets=[0, 1, 2, 2])).decision, "hold")

    def test_tied_conflicting_scans_are_held_but_identical_kinds_are_harmless(self):
        for other in ("delivered", "exception", "collected", "in_transit"):
            result = assess(events("order_opened", "delivered", other, offsets=(0, 3, 3)))
            self.assertEqual(result.reason, "delivery_scan" if other == "delivered" else "simultaneous")

    def test_opening_must_precede_other_events(self):
        for facts in [events("delivered"), events("order_opened", "order_opened"),
                      events("packed", "order_opened")]:
            self.assertEqual(assess(facts).reason, "chronology")

    def test_do_not_mix_parcels_or_repeat_identity(self):
        first = events("order_opened")[0]
        other = Event("A", "E-1", "packed", "warehouse", first.at, "Q")
        for data in ([], [first, other], [first, first]):
            with self.assertRaises(Invalid):
                assess(data)


class Contract(unittest.TestCase):
    def test_source_and_fields(self):
        row = events("delivered")[0].dump()
        for change in ({"source": "store"}, {"kind": "unknown"}, {"kind": []}, {"extra": "DROP"},
                       {"event_id": "é"}, {"order": "=2+3"}, {"parcel": "P"*47},
                       {"at": "2026-02-29T12:00:00Z"}, {"at": "2026-01-02T00:00:00+"}):
            with self.subTest(change=change), self.assertRaises(Invalid):
                Event.load({**row, **change})
        self.assertEqual(Event.load(row).dump(), row)

    def test_json_duplicate_keys_and_invalid_values(self):
        for raw in (b'{"order":"A","order":"B"}', b'[NaN]', b'{"a":Infinity}', b'\xff', b'['*2000):
            with self.assertRaises(Invalid):
                parse_json(raw)
