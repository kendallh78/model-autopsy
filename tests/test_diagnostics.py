"""Recompute saved Databricks findings and test a valid issue-ID substitution."""

import json
from pathlib import Path
import unittest

from databricks.diagnose_preprocessing import (
    diagnose_competing_changes,
    diagnose_preprocessing,
)
from databricks.verify_factorial_replay import ROOT, read_js_data


class DiagnosticTests(unittest.TestCase):
    def test_saved_competing_causes(self):
        path = Path(__file__).with_name("competing-causes.json")
        fixture = json.loads(path.read_text(encoding="utf-8"))
        published = read_js_data(ROOT / "site" / "pipeline-evidence.js", "pipelineEvidence")
        published_cases = {case["id"]: case for case in published["cases"]}
        self.assertEqual(published_cases.keys(), fixture["expected"].keys())
        for case, labels in fixture["case_inputs"].items():
            with self.subTest(case=case):
                traces = {
                    phase: fixture["traces"].get(label)
                    for phase, label in zip(fixture["phase_order"], labels)
                }
                result = diagnose_competing_changes(traces, fixture["allowed_issue_ids"])
                self.assertEqual(result["finding"], fixture["expected"][case])
                summary = published_cases[case]
                self.assertEqual(summary["expected"], fixture["expected"][case])
                self.assertEqual(summary["finding"], result["finding"])
                self.assertEqual(summary["impact"], result.get("impact"))
                changed_labels = result.get("extraction_labels_changed")
                self.assertEqual(
                    summary["changed_extraction_labels"],
                    len(changed_labels) if changed_labels is not None else None,
                )
                expected_impact = fixture["expected_impact"].get(case, {})
                for metric, expected in expected_impact.items():
                    self.assertEqual(result[metric], expected)

    def test_valid_issue_id_can_still_be_wrong(self):
        source_issue = "billing_invoice_copy"
        wrong_issue = "billing_invoice_wrong_amount"
        ticket = {
            "ticket_id": 1,
            "extracted_issue_id": source_issue,
            "product": "Payment Gateway",
            "channel": "Chat",
            "feature_issue_id": source_issue,
            "recommend_automation": True,
            "simulated_auto_resolved": 1,
        }
        reference = {
            "scorer_id": "fixed-scorer",
            "preprocessing_id": "original",
            "tickets": [ticket],
        }
        incident = {
            **reference,
            "preprocessing_id": "changed",
            "tickets": [{**ticket, "feature_issue_id": wrong_issue, "recommend_automation": False}],
        }
        result = diagnose_preprocessing(reference, incident, reference, [source_issue, wrong_issue])
        self.assertEqual(result["finding"], "preprocessing_failure_supported")
        self.assertEqual(result["newly_invalid_issue_ids"], [])
        self.assertEqual(result["valid_substitution_ticket_ids"], [1])
        self.assertEqual(result["restored_routes"], [1])


if __name__ == "__main__":
    unittest.main()
