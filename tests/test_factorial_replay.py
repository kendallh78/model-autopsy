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

    def test_exported_handoff_trace_keeps_extraction_fixed(self):
        rebuilt = build_from_repository()
        example = rebuilt["examples"][0]
        self.assertEqual(example["ticket_id"], 61992)
        self.assertEqual(
            {(state["prompt"], state["preprocessing"]) for state in example["states"]},
            {("A", "original"), ("A", "defective"), ("B", "original"), ("B", "defective")},
        )
        for state in example["states"]:
            original = state["preprocessing"] == "original"
            self.assertEqual(state["extracted_issue_id"], "authentication_account_locked")
            self.assertEqual(
                state["feature_issue_id"],
                "authentication_account_locked" if original else "authentication-account-locked",
            )
            self.assertEqual(state["feature_valid"], original)
            self.assertEqual(state["recommend_automation"], original)
        self.assertEqual(rebuilt["preprocessing_impact"], {
            "unusable_ids": 49, "changed_routes": 23, "already_human_review": 26,
        })
