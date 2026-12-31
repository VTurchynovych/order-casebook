from contextlib import redirect_stdout, redirect_stderr
from http.client import HTTPConnection
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from casebook import samples, store
from casebook.__main__ import main
from casebook.model import json_text, parse_json
from casebook.server import Server, ASSETS
from tools.build_demo import ROOT, build, scenarios
from tools.benchmark import run as score_claims


class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        db = Path(folder.name) / "app.sqlite3"
        with store.session(db) as con:
            store.setup(con)
            store.seed(con, samples.build())
        cls.server = Server(db, 0)
        cls.addClassCleanup(cls.server.server_close)
        worker = Thread(target=cls.server.serve_forever, daemon=True)
        worker.start()
        cls.addClassCleanup(worker.join, 4)
        cls.addClassCleanup(cls.server.shutdown)

    def call(self, method, path, status, data=None, headers=None):
        host = self.server.authority
        h = {"Origin": "http://"+host, "Content-Type": "application/json", **(headers or {})}
        conn = HTTPConnection(host, timeout=4)
        try:
            if isinstance(data, dict):
                data = json_text(data).encode()
            conn.request(method, path, data, h)
            resp = conn.getresponse()
            raw = resp.read()
            self.assertEqual(resp.status, status, raw[:200])
            self.assertEqual(int(resp.getheader("Content-Length")), len(raw))
            self.assertEqual(resp.getheader("Cache-Control"), "no-store")
            self.assertIn("frame-ancestors 'none'", resp.getheader("Content-Security-Policy"))
            if resp.getheader("Content-Type").startswith("application/json"):
                return parse_json(raw)
            if path.endswith(".csv"):
                self.assertIn("attachment", resp.getheader("Content-Disposition"))
            return raw.decode("utf-8")
        finally:
            conn.close()

    def test_assets_and_readback(self):
        for route in ASSETS:
            self.assertGreater(len(self.call("GET", route, 200)), 300)
        self.assertEqual(len(self.call("GET", "/api/cases", 200)["cases"]), 12)
        self.assertEqual(len(self.call("GET", "/api/report.csv", 200).splitlines()), 13)
        self.call("GET", "/api/cases/BK-4999", 404)
        self.call("GET", "/.runtime/demo.sqlite3", 404)
        self.call("GET", "/casebook/samples.py", 404)

    def test_require_local_headers_and_bounded_json(self):
        self.call("GET", "/", 403, headers={"Host": "invalid.local"})
        self.call("POST", "/api/review", 403, {}, {"Origin": "null"})
        self.call("POST", "/api/advance", 415, b"{}", {"Content-Type": "text/plain"})
        self.call("POST", "/api/review", 413, b"x"*4097)
        self.call("POST", "/api/advance", 400, b'{"a":1,"a":2}')
        self.call("POST", "/api/check", 400, b"[]")
        self.call("POST", "/api/send", 404, {})

    def test_optimistic_review_from_two_operators(self):
        key = "/api/cases/BK-4101"
        a = self.call("GET", key, 200)
        token = {"order": a["order_id"], "policy": a["policy"], "revision": a["revision"]}
        goal = {**token, "template": "collected", "evidence": a["evidence"]}
        self.assertEqual(self.call("POST", "/api/check", 200, goal)["verdict"], "reject")
        self.call("POST", "/api/review", 400, {**token, "action": "reviewed"})
        self.call("POST", "/api/advance", 400, {**token, "next": "delivered"})
        self.call("POST", "/api/review", 200, {**token, "action": "escalated"})
        b = self.call("POST", "/api/advance", 200, token)
        self.call("POST", "/api/check", 409, goal)
        self.call("POST", "/api/review", 409, {**token, "action": "escalated"})
        self.call("POST", "/api/advance", 409, token)
        self.assertEqual(self.call("GET", key, 200), b)
        self.assertEqual(len(b["reviews"]), 1)
        self.assertIsNone(b["current"])
        claim = {**goal, "revision": b["revision"], "evidence": b["evidence"]}
        self.assertEqual(self.call("POST", "/api/check", 200, claim)["verdict"], "review")
        self.assertEqual(self.call("GET", key, 200), b)

    def test_closed_case_no_next(self):
        item = self.call("GET", "/api/cases/BK-4106", 200)
        self.assertIsNone(item["next"])
        self.call("POST", "/api/advance", 400,
                  dict(order=item["order_id"], revision=item["revision"], policy=item["policy"]))


class Interface(unittest.TestCase):
    def test_explicit_claim_examples(self):
        score = score_claims()
        self.assertEqual(score["count"], 24)
        self.assertFalse(score["mismatches"])
        self.assertEqual(score["outcomes"], {"invalid": 1, "review": 3, "stale": 1, "reject": 19})

    def test_standalone_file_generated_from_python(self):
        html = (ROOT / "demo.html").read_bytes()
        self.assertEqual(html, build().encode())
        self.assertNotIn(b"<script defer src=", html)
        self.assertNotIn(b"const tape = null;", html)
        self.assertIn(b"connect-src 'none'", html)
        frames = scenarios()
        self.assertEqual(len(frames), 12)
        for key, rows in frames.items():
            self.assertIsNone(rows[-1]["next"])
            for left, right in zip(rows, rows[1:]):
                self.assertEqual(left["order_id"], key)
                self.assertEqual(left["next"], right["events"][-1]["kind"])
                self.assertEqual(left["revision"]+1, right["revision"])

    def test_command_preview_and_import(self):
        with TemporaryDirectory() as path:
            def cli(*args, expected=0):
                out, err = StringIO(), StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    status = main(["--db", str(Path(path)/"cli.db"), *args])
                self.assertEqual(status, expected, err.getvalue())
                self.assertNotIn("Traceback", err.getvalue())
                return out.getvalue()

            source = str(ROOT / "examples/carrier.csv")
            initial = cli("report")
            self.assertIn('"mode":"preview"', cli("scans", source))
            self.assertEqual(cli("report"), initial)
            self.assertIn('"added":3', cli("scans", source, "--apply"))
            self.assertIn('"replayed":4', cli("scans", source, "--apply"))
            after = cli("report")
            self.assertNotEqual(initial, after)
            self.assertIn('"added":0', cli("ingest", str(ROOT / "examples/collection.json")))
            cli("ingest", source, expected=2)
            cli("ingest", str(Path(path) / "not-present.json"), expected=2)
            self.assertEqual(after, cli("report"))
            self.assertEqual(len(parse_json(cli("cases").encode())["cases"]), 12)
