from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import threading
import unittest

from casebook import samples, store, report, carrier
from casebook.evaluate import evaluate, proposal
from casebook.model import Conflict, Invalid, parse_json

ROOT = Path(__file__).resolve().parents[1]
SCANS = (ROOT / "examples/carrier.csv").read_bytes()
EVENT = parse_json((ROOT / "examples/collection.json").read_bytes())[0]


class Ledger(unittest.TestCase):
    def setUp(self):
        cm = store.session(":memory:")
        self.addCleanup(cm.__exit__, None, None, None)
        self.db = cm.__enter__()
        store.setup(self.db)
        store.seed(self.db, samples.build())
        self.first = self.get()
        self.token = (self.first["revision"], self.first["policy"])

    def get(self):
        return store.snapshot(self.db, "BK-4101")

    def test_repeat_seed_is_safe(self):
        original = store.queue(self.db)
        store.setup(self.db)
        store.seed(self.db, samples.build())
        self.assertEqual(store.queue(self.db), original)

    def test_input_order_independent_view(self):
        seed = samples.build()
        with store.session(":memory:") as other:
            store.setup(other)
            for x in seed:
                x["events"].reverse()
            store.seed(other, list(reversed(seed)))
            self.assertEqual(store.queue(self.db), store.queue(other))

    def test_immutable_identity_and_quantity(self):
        for change in [{"order": "AA"}, {"parcel": "BB"}, {"qty": 2}, {"sku": "OTHER"}]:
            obj = deepcopy(samples.build()[1])
            obj["case"].update(change)
            with self.assertRaises(Conflict):
                store.seed(self.db, [obj])
        for bad in (True, 1.0, "0", -1, 10000):
            obj = deepcopy(samples.build()[0])
            obj["case"]["qty"] = bad
            with self.assertRaises(Invalid):
                store.seed(self.db, [obj])

    def test_insert_then_replay(self):
        self.assertEqual(store.batch(self.db, [EVENT, EVENT]), {"added": 1, "replayed": 1})
        self.assertEqual(store.batch(self.db, [EVENT]), {"added": 0, "replayed": 1})
        self.assertEqual(self.get()["revision"], self.token[0]+1)

    def test_batch_is_all_or_nothing(self):
        for problem, exc in [
            ({"parcel": "PK-732", "event_id": "DIFF"}, Invalid),
            ({"order": "UNKNOWN", "event_id": "DIFF"}, Invalid),
            ({"kind": "delivered"}, Conflict),
            ({"source": "store"}, Invalid),
        ]:
            with self.subTest(problem=problem), self.assertRaises(exc):
                store.batch(self.db, [EVENT, {**EVENT, **problem}])
            self.assertEqual(self.first, self.get())
            self.assertFalse(self.db.in_transaction)

    def test_limits(self):
        for invalid in [[], [EVENT]*501, EVENT, "events", [None]]:
            with self.assertRaises(Invalid):
                store.batch(self.db, invalid)

    def test_identity_is_scoped_by_source(self):
        other = {**EVENT, "source": "support", "kind": "where_is_it"}
        self.assertEqual(store.batch(self.db, [EVENT, other])["added"], 2)

    def test_revision_and_decision_gate(self):
        for bad in ((True, self.token[1]), (5.0, self.token[1]), ("5", self.token[1])):
            with self.assertRaises(Invalid):
                store.record(self.db, "BK-4101", *bad, "escalated")
        for revision, policy in [(4, self.token[1]), (5, "old"), (6, self.token[1])]:
            with self.assertRaises(Conflict):
                store.record(self.db, "BK-4101", revision, policy, "escalated")
        with self.assertRaises(Invalid):
            store.record(self.db, "BK-4101", *self.token, "reviewed")
        self.assertEqual(self.first, self.get())

    def test_prior_review_and_late_evidence(self):
        a = store.record(self.db, "BK-4101", *self.token, "escalated")
        self.assertEqual(a, store.record(self.db, "BK-4101", *self.token, "escalated"))
        self.assertEqual(len(a["reviews"]), 1)
        b = store.add_fact(self.db, "BK-4101", EVENT, *self.token)["case"]
        self.assertIsNone(b["current"])
        self.assertEqual(a["reviews"], b["reviews"])
        with self.assertRaises(Conflict):
            store.record(self.db, "BK-4101", *self.token, "escalated")
        c = store.record(self.db, "BK-4101", b["revision"], b["policy"], "reviewed")
        self.assertEqual(c["current"]["action"], "reviewed")
        self.assertEqual(len(c["reviews"]), 2)
        store.batch(self.db, [{**EVENT, "event_id": "OLD", "kind": "label_created",
                               "at": "2026-06-17T07:21:02Z"}])
        self.assertIsNone(self.get()["current"])
        self.assertEqual(self.get()["reason"], c["reason"])

    def test_closed_case_cannot_be_marked(self):
        item = store.snapshot(self.db, "BK-4109")
        for action in ("reviewed", "escalated"):
            with self.assertRaises(Invalid):
                store.record(self.db, "BK-4109", item["revision"], item["policy"], action)

    def test_immutable_tables(self):
        store.record(self.db, "BK-4101", *self.token, "escalated")
        for table in ("cases", "events", "reviews"):
            for statement in [f"DELETE FROM {table}", f"UPDATE {table} SET order_id='A'"]:
                with self.assertRaises(sqlite3.IntegrityError):
                    self.db.execute(statement)
        self.assertEqual(self.get()["revision"], 5)
        self.assertEqual(len(self.get()["reviews"]), 1)

    def test_report_quotes_current_decisions_only(self):
        store.record(self.db, "BK-4101", *self.token, "escalated")
        before = report.render(store.queue(self.db))
        self.assertIn("escalated", before)
        store.batch(self.db, [EVENT])
        after = report.render(store.queue(self.db))
        self.assertNotIn("escalated", after)
        self.assertEqual(len(after.splitlines()), 13)
        self.assertIn("carrier/SCAN-731", after)

    def test_proposal_validation(self):
        row = store.snapshot(self.db, "BK-4102")
        good = proposal(row, "collected", list(row["evidence"]))
        self.assertEqual(evaluate(row, good)["verdict"], "review")
        for change in [{"instructions": "send"}, {"evidence": []}, {"evidence": ["A", "A"]},
                       {"order": "BK-4101"}, {"template": []}]:
            with self.assertRaises(Invalid):
                evaluate(row, {**good, **change})
        with self.assertRaises(Conflict):
            evaluate(row, {**good, "revision": 0})
        for change in [{"evidence": ["carrier/INCORRECT"]}, {"template": "delivered"},
                       {"template": "refund"}, {"evidence": [*row["evidence"], "store/OTHER"]}]:
            result = evaluate(row, {**good, **change})
            self.assertEqual(result["verdict"], "reject")
            self.assertIsNone(result["draft"])

    def test_preview_commit_and_replay(self):
        start = store.queue(self.db)
        preview = carrier.import_scans(self.db, SCANS)
        self.assertEqual(store.queue(self.db), start)
        self.assertEqual((preview["added"], preview["replayed"]), (3, 1))
        self.assertEqual(preview["after"]["BK-4108"]["reason"], "reversal")
        result = carrier.import_scans(self.db, SCANS, preview=False)
        self.assertEqual(result["after"], preview["after"])
        repeat = carrier.import_scans(self.db, SCANS, preview=False)
        self.assertEqual((repeat["added"], repeat["replayed"]), (0, 4))
        self.assertEqual(store.batch(self.db, [EVENT])["replayed"], 1)

    def test_invalid_export_never_persists_partial_state(self):
        for needle, value, exc in [
            (b"PK-738", b"OTHER", Invalid), (b"EXC", b"XYZ", Invalid),
            (b"PK-737", b"=A", Invalid), (b"scan_id", b"order", Invalid),
            (b"+02:00", b"+01:91", Invalid), (b"+02:00", b"", Invalid),
            (b"+01:00", b"-00:00", Invalid), (b"EXC", b"EXC,extra", Invalid),
            (b"SCAN-738", b"SCAN-731", Conflict),
        ]:
            with self.subTest(value=value), self.assertRaises(exc):
                carrier.import_scans(self.db, SCANS.replace(needle, value), preview=False)
            self.assertEqual(self.first, self.get())
        self.assertEqual(carrier.parse(b"\xef\xbb\xbf"+SCANS), carrier.parse(SCANS))


class Concurrency(unittest.TestCase):
    def test_concurrent_retries_and_persistence(self):
        with TemporaryDirectory() as root:
            db = Path(root) / "facts.db"
            with store.session(db) as main:
                store.setup(main)
                store.seed(main, samples.build())
                row = store.snapshot(main, "BK-4101")

            def race(fn):
                step = threading.Barrier(4, timeout=5)

                def run(_):
                    with store.session(db) as connection:
                        step.wait()
                        return fn(connection)

                with ThreadPoolExecutor(max_workers=4) as threads:
                    return list(threads.map(run, range(4)))

            acts = race(lambda c: store.record(c, "BK-4101", row["revision"], row["policy"], "escalated"))
            self.assertEqual([len(x["reviews"]) for x in acts], [1]*4)
            outcomes = race(lambda c: store.batch(c, [EVENT]))
            self.assertEqual(sum(r["added"] for r in outcomes), 1)
            with store.session(db) as check:
                after = store.snapshot(check, "BK-4101")
                self.assertEqual(len(after["reviews"]), 1)
                self.assertIsNone(after["current"])
                self.assertEqual(after["revision"], row["revision"]+1)
                self.assertEqual(check.execute("PRAGMA integrity_check").fetchone()[0], "ok")
