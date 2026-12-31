"""Score constrained assistant proposals against the specific case snapshot.

An assistant may suggest an already written template and supporting event refs.
Free text, unsupported claims and instructions are outside this boundary.
"""
from .model import Invalid, exact
from .store import require_current


def evaluate(item, proposal):
    exact(proposal, {"order", "revision", "policy", "template", "evidence"})
    refs = proposal["evidence"]
    if (proposal["order"] != item["order_id"] or not isinstance(proposal["template"], str)
            or not isinstance(refs, list) or not 1 <= len(refs) <= 10
            or any(not isinstance(x, str) or len(x) > 65 for x in refs)
            or len(refs) != len(set(refs))):
        raise Invalid("Malformed proposal or wrong case")
    require_current(item, proposal["revision"], proposal["policy"])
    checks = {
        "eligible": item["decision"] == "review",
        "claim": proposal["template"] in item["allowed"],
        "sources": set(refs) == set(item["evidence"]),
    }
    verdict = "review" if all(checks.values()) else "reject"
    return {"verdict": verdict, "checks": checks,
            "draft": item["draft"] if verdict == "review" else None}


def proposal(item, template, references):
    return {"order": item["order_id"], "policy": item["policy"], "revision": item["revision"],
            "template": template, "evidence": references}
