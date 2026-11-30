"""Check that the published eight-cell fixture matches the saved traces."""

import unittest

from databricks.verify_factorial_replay import ROOT, build_from_repository, read_js_data


class FactorialReplayTests(unittest.TestCase):
    def test_replays_match_published_evidence(self):
        rebuilt = build_from_repository()
        published = read_js_data(ROOT / "site" / "factorial-evidence.js", "factorialEvidence")
        self.assertEqual(rebuilt, published)
        self.assertEqual(rebuilt["tickets"], 200)
        self.assertEqual(
            [(row["errors"], row["total"]) for row in rebuilt["results"]],
            [(44, 200), (60, 244), (63, 200), (79, 244),
             (45, 200), (59, 244), (64, 200), (78, 244)],
        )
