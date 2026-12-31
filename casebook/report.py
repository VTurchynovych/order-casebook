"""Short case ledger for offline audit."""
import csv
from io import StringIO

FIELDS = ["order_id", "parcel", "sku", "qty", "revision", "policy",
          "decision", "reason", "owner", "evidence", "latest_review"]


def render(items):
    result = StringIO(newline="")
    writer = csv.DictWriter(result, fieldnames=FIELDS, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    for item in sorted(items, key=lambda x: x["order_id"]):
        writer.writerow({**item, "evidence": "|".join(item["evidence"]),
                         "latest_review": (item["current"] or {}).get("action", "")})
    return result.getvalue()
