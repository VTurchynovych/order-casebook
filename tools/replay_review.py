"""Reproduce the two-tab review in docs/review.mp4 on an isolated local server."""
from __future__ import annotations

import json
import sys
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from casebook import samples, store
from casebook.server import Server


def require(condition, detail):
    if not condition:
        raise RuntimeError(detail)


def context(case):
    return {"order": case["order_id"], "revision": case["revision"], "policy": case["policy"]}


def run():
    trace = []

    def request(actor, path, status, data=None):
        host = server.authority
        method = "POST" if data is not None else "GET"
        request_body = json.dumps(data).encode() if data is not None else None
        headers = {"Content-Type": "application/json", "Origin": "http://" + host}
        conn = HTTPConnection(host, timeout=4)
        try:
            conn.request(method, "/api/" + path, request_body, headers)
            response = conn.getresponse()
            body = json.loads(response.read())
            require(response.status == status, f"{actor} {method} {path} returned {response.status}")
            trace.append({"tab": actor, "method": method, "path": path, "http": response.status})
            if data is not None:
                trace[-1]["revision_sent"] = data["revision"]
            if "revision" in body:
                trace[-1].update(revision=body["revision"], saved_reviews=len(body["reviews"]))
            if "verdict" in body:
                trace[-1].update(template=data["template"], verdict=body["verdict"])
            return body
        finally:
            conn.close()

    def check_claim(case, template, expected):
        answer = request("A", "check", 200, {**context(case), "evidence": case["evidence"],
                                             "template": template})
        require(answer["verdict"] == expected, f"Unexpected verdict for {template}")
        require(bool(answer["draft"]) == (expected == "review"), "Draft and verdict disagree")

    with TemporaryDirectory() as folder:
        path = Path(folder) / "trial.sqlite"
        with store.session(path) as db:
            store.setup(db)
            store.seed(db, samples.build())
        with Server(path, 0) as server:
            worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            worker.start()
            try:
                case = "cases/BK-4101"
                a = request("A", case, 200)
                b = request("B", case, 200)
                require(a == b and a["revision"] == 5, "Start with identical snapshots")
                check_claim(a, "collected", "reject")

                saved = request("B", "review", 200, {**context(b), "action": "escalated"})
                newer = request("B", "advance", 200, context(b))
                require(newer["revision"] == 6 and newer["allowed"] == ["collected"],
                        "Pickup scan must support only a collection claim")

                request("A", "review", 409, {**context(a), "action": "escalated"})
                live = request("A", case, 200)
                require(live == newer, "A stale write changed the case")
                require(len(live["reviews"]) == 1 and live["reviews"] == saved["reviews"]
                        and live["current"] is None, "A prior review was lost or carried forward")
                check_claim(live, "delivered", "reject")
                check_claim(live, "collected", "review")
                require(request("A", case, 200) == live, "A proposal check changed the case")
            finally:
                server.shutdown()
                worker.join(timeout=3)
                require(not worker.is_alive(), "Local server did not stop")
    return trace


if __name__ == "__main__":
    for event in run():
        print(json.dumps(event, sort_keys=True))
