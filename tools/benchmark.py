"""Run a fixed set of labelled proposals against the review gate."""
from collections import Counter
import csv
from pathlib import Path
import sys
import json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from casebook import store, samples
from casebook.evaluate import evaluate
from casebook.model import Invalid, Conflict


def run():
    with store.session(":memory:") as db:
        store.setup(db)
        store.seed(db, samples.build())
        items = {x["order_id"]: x for x in store.queue(db)}
    with (ROOT / "examples/claims.csv").open("r", encoding="utf-8", newline="") as src:
        rows = list(csv.DictReader(src))
    if not rows or len({r["name"] for r in rows}) != len(rows):
        raise ValueError("Check scenario names")
    counts = Counter()
    mismatches = []
    for row in rows:
        item = items[row["order"]]
        body = {"order": row["order"], "template": row["template"], "policy": "dispatch-1",
                "revision": int(row["revision"]), "evidence": row["evidence"].split("|")}
        try:
            result = evaluate(item, body)
            outcome = result["verdict"]
            if bool(result["draft"]) != (outcome == "review"):
                raise RuntimeError("Unexpected draft availability")
        except Conflict:
            outcome = "stale"
        except Invalid:
            outcome = "invalid"
        counts[outcome] += 1
        if outcome != row["expect"]:
            mismatches.append({"name": row["name"], "expected": row["expect"], "got": outcome})
    return {"count": len(rows), "outcomes": dict(counts), "mismatches": mismatches}


if __name__ == "__main__":
    report = run()
    print(json.dumps(report, indent=2, sort_keys=True))
    sys.exit(1 if report["mismatches"] else 0)
