"""Verify and export the eight comparisons from the saved Databricks traces."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONDITIONS = {
    ("A", "original"): "alternate_reference",
    ("A", "defective"): "alternate_defective",
    ("B", "original"): "reference",
    ("B", "defective"): "preprocessing_only",
}
HANDOFF_EXAMPLE_ID = 61992


def read_js_data(path, name):
    prefix = f"const {name} = "
    source = path.read_text(encoding="utf-8").strip()
    if not source.startswith(prefix) or not source.endswith(";"):
        raise ValueError(f"Unexpected evidence format in {path}")
    return json.loads(source[len(prefix):-1])


def index_tickets(rows):
    tickets = {row["ticket_id"]: row for row in rows}
    if len(rows) != 200 or len(tickets) != 200:
        raise ValueError("Each condition must contain 200 unique ticket IDs.")
    return tickets


def build_factorial_evidence(replay, saved):
    """Join by ticket ID and verify the factor settings before weighting."""
    if saved["source_replay_run_id"] != replay["replay_run_id"]:
        raise ValueError("The pipeline traces did not originate from this routing replay.")

    tickets = index_tickets(replay["tickets"])
    traces = {setting: saved["traces"][name] for setting, name in CONDITIONS.items()}
    expected_scorer = f'pilot-issue-classifier:{replay["replay_run_id"]}:threshold={replay["threshold"]}'
    taxonomy = set(saved["allowed_issue_ids"])
    rows = {}
    for setting, trace in traces.items():
        _, preprocessing = setting
        if trace["scorer_id"] != expected_scorer:
            raise ValueError("The classifier or threshold differs across conditions.")
        if trace["preprocessing_id"] != ("v1" if preprocessing == "original" else "v2"):
            raise ValueError(f"Unexpected preprocessing version for {setting}.")
        indexed = index_tickets(trace["tickets"])
        if indexed.keys() != tickets.keys():
            raise ValueError(f"Ticket IDs do not match for {setting}.")
        rows[setting] = indexed

    results = []
    for (prompt, preprocessing), trace in rows.items():
        errors_by_group = {False: 0, True: 0}
        totals_by_group = {False: 0, True: 0}
        for ticket_id, ticket in tickets.items():
            row = trace[ticket_id]
            reference = rows[("B", "original")][ticket_id]
            prediction = ticket[prompt]
            label = ticket["simulated_auto_resolved"]
            issue = prediction["issue_type_id"]
            if row["extracted_issue_id"] != issue or row["simulated_auto_resolved"] != label:
                raise ValueError(f"Extraction or simulated outcome mismatch for ticket {ticket_id}.")
            if any(row[field] != reference[field] for field in ("product", "channel")):
                raise ValueError(f"Metadata differs for ticket {ticket_id}.")

            feature = issue.strip().lower() if issue is not None else None
            if preprocessing == "defective" and row["product"] == "Payment Gateway" and feature in taxonomy:
                feature = feature.replace("_", "-")
            expected_route = feature in taxonomy and prediction["recommend_automation"]
            is_error = row["recommend_automation"] != label
            if row["feature_issue_id"] != feature or row["recommend_automation"] != expected_route:
                raise ValueError(f"Feature or routing replay mismatch for ticket {ticket_id}.")
            if preprocessing == "original" and is_error != prediction["decision_error"]:
                raise ValueError(f"Saved routing error mismatch for ticket {ticket_id}.")
            performance = ticket["performance_ticket"]
            errors_by_group[performance] += is_error
            totals_by_group[performance] += 1

        for mix, weight in (("usual", 1), ("performance-heavy", 3)):
            results.append({
                "prompt": prompt,
                "preprocessing": preprocessing,
                "mix": mix,
                "errors": errors_by_group[False] + weight * errors_by_group[True],
                "total": totals_by_group[False] + weight * totals_by_group[True],
            })

    example_ids = [HANDOFF_EXAMPLE_ID]
    example_ids.extend(
        ticket_id for ticket_id, ticket in tickets.items()
        if ticket_id != HANDOFF_EXAMPLE_ID
        and ticket["A"]["recommend_automation"] != ticket["B"]["recommend_automation"]
    )
    examples = []
    for ticket_id in example_ids:
        ticket = tickets[ticket_id]
        states = []
        for (prompt, preprocessing), trace in rows.items():
            row = trace[ticket_id]
            states.append({
                "prompt": prompt,
                "preprocessing": preprocessing,
                "extracted_issue_id": row["extracted_issue_id"],
                "feature_issue_id": row["feature_issue_id"],
                "feature_valid": row["feature_issue_id"] in taxonomy,
                "recommend_automation": row["recommend_automation"],
            })
        examples.append({
            "ticket_id": ticket_id,
            "message": ticket["rewritten_description"],
            "simulated_auto_resolved": ticket["simulated_auto_resolved"],
            "states": states,
        })

    reference = rows[("B", "original")]
    defective = rows[("B", "defective")]
    newly_invalid = [
        ticket_id for ticket_id in tickets
        if reference[ticket_id]["feature_issue_id"] in taxonomy
        and defective[ticket_id]["feature_issue_id"] not in taxonomy
    ]
    return {
        "tickets": len(tickets),
        "routing_run_id": replay["replay_run_id"],
        "preprocessing_run_id": saved["investigation_run_id"],
        "results": results,
        "examples": examples,
        "preprocessing_impact": {
            "unusable_ids": len(newly_invalid),
            "changed_routes": sum(
                reference[ticket_id]["recommend_automation"] != defective[ticket_id]["recommend_automation"]
                for ticket_id in tickets
            ),
            "already_human_review": sum(
                not reference[ticket_id]["recommend_automation"]
                and not defective[ticket_id]["recommend_automation"]
                for ticket_id in newly_invalid
            ),
        },
    }


def build_from_repository():
    replay = read_js_data(ROOT / "site" / "routing-evidence.js", "evidence")
    saved = json.loads((ROOT / "tests" / "competing-causes.json").read_text(encoding="utf-8"))
    return build_factorial_evidence(replay, saved)


if __name__ == "__main__":
    result = json.dumps(build_from_repository(), indent=2)
    (ROOT / "site" / "factorial-evidence.js").write_text(
        f"const factorialEvidence = {result};\n", encoding="utf-8",
    )
