"""Keep the abbreviated demonstration trace reproducible without timestamps."""
import json
import unittest
from tools.replay_review import ROOT, run


class ReviewReplay(unittest.TestCase):
    def test_published_results_match_a_fresh_local_session(self):
        path = ROOT / "examples" / "two_tabs.jsonl"
        wanted = [json.loads(row) for row in path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(run(), wanted)
        self.assertEqual([r["http"] for r in wanted if r["path"] == "review"], [200, 409])
        self.assertEqual(wanted[-1]["saved_reviews"], 1)
        self.assertEqual(wanted[-1]["revision"], 6)
        self.assertEqual([r["verdict"] for r in wanted if r["path"] == "check"],
                         ["reject", "reject", "review"])


if __name__ == "__main__":
    unittest.main()
