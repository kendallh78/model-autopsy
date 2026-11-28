# Databricks notebook source
# MAGIC %md
# MAGIC # Model Autopsy · Diagnose a preprocessing failure
# MAGIC Put this notebook, `diagnose_preprocessing.py`, and the existing `pilot.py`
# MAGIC in the same workspace folder. **Run all**. The notebook uses the existing replay
# MAGIC artifact and Parquet file. It makes no new calls to the LLM.
# MAGIC The second test table checks simultaneous extraction and preprocessing changes.

# COMMAND ----------

import hashlib
import importlib
import json
from pathlib import Path
import random

import mlflow
from pyspark.sql import functions as F

import diagnose_preprocessing as diagnostic
from pilot import COLUMNS, THRESHOLD, fit_rates, is_holdout, ticket_label

# Pick up helper files edited in the workspace since the last notebook run.
importlib.reload(diagnostic)

REPLAY_RUN_ID = "b14382fedac04314b4ebd60038860f5c"
RAW_VOLUME = Path("/Volumes/workspace/model_autopsy/raw")
PARQUET = str(RAW_VOLUME / "train-00000-of-00001.parquet")
replay_path = mlflow.artifacts.download_artifacts(
    artifact_uri=f"runs:/{REPLAY_RUN_ID}/browser-replay.json"
)
replay_bytes = Path(replay_path).read_bytes()
replay = json.loads(replay_bytes)
if replay["replay_run_id"] != REPLAY_RUN_ID or replay["threshold"] != THRESHOLD:
    raise ValueError("The saved replay does not match the expected run and classifier threshold.")
taxonomy = set(
    row.issue_type_id for row in
    spark.read.parquet(PARQUET).select("issue_type_id").where(F.col("issue_type_id").isNotNull()).distinct().collect()
)

cohort = (
    spark.read.parquet(PARQUET)
    .select(*COLUMNS)
    .orderBy(F.sha2(F.col("ticket_id").cast("string"), 256), F.col("ticket_id"))
    .limit(20_000)
    .collect()
)
source = {row["ticket_id"]: row.asDict() for row in cohort}
training = []
for row in source.values():
    label = ticket_label(row["auto_resolved"])
    if not is_holdout(row["ticket_id"]) and label is not None:
        training.append((row, label))
if len(source) != 20_000 or len(training) != 14_340:
    raise ValueError("The Parquet file did not reproduce the pilot training cohort.")

fields = ("product", "channel")
prior = sum(label for _, label in training) / len(training)
metadata_rates = fit_rates(training, fields, lambda key: prior)
issue_rates = fit_rates(training, ("issue_type_id",), lambda key: prior)
joint_rates = fit_rates(
    training, (*fields, "issue_type_id"),
    lambda key: issue_rates.get((key[-1],), metadata_rates.get(key[:-1], prior)),
)
scorer_id = f"pilot-issue-classifier:{REPLAY_RUN_ID}:threshold={THRESHOLD}"

# COMMAND ----------


def reference_transform(issue, product):
    return issue.strip().lower() if issue is not None else None


def candidate_transform(issue, product):
    normalized = reference_transform(issue, product)
    # Inject a delimiter regression in one product branch, independently of outcomes.
    if product == "Payment Gateway" and normalized in taxonomy:
        return normalized.replace("_", "-")
    return normalized


def healthy_transform(issue, product):
    return issue.lower().strip() if issue is not None else None


def valid_remap_transform(issue, product):
    issue = reference_transform(issue, product)
    if issue == "billing_invoice_copy":
        return "billing_invoice_wrong_amount"
    return issue


def score_ticket(row, issue, transform):
    product, channel = row["product"], row["channel"]
    feature = transform(issue, product)
    score = None
    if feature in taxonomy:
        key = (product, channel)
        score = joint_rates.get(
            (*key, feature), issue_rates.get((feature,), metadata_rates.get(key, prior))
        )
    return {
        "ticket_id": row["ticket_id"],
        "extracted_issue_id": issue,
        "product": product,
        "channel": channel,
        "feature_issue_id": feature,
        "recommend_automation": score is not None and score >= THRESHOLD,
        "simulated_auto_resolved": ticket_label(row["auto_resolved"]),
        "score": score,
    }


def run_pipeline(transform, preprocessing_id, issue_ids):
    traces = []
    for ticket in replay["tickets"]:
        ticket_id = ticket["ticket_id"]
        row = source[ticket_id]
        label = ticket_label(row["auto_resolved"])
        if (
            not is_holdout(ticket_id) or label != ticket["simulated_auto_resolved"]
            or row["issue_type_id"] != ticket["reference_issue_type_id"]
        ):
            raise ValueError(f"Ticket {ticket_id} did not match the saved held-out replay.")
        traces.append(score_ticket(row, issue_ids[ticket_id], transform))
    return {
        "scorer_id": scorer_id, "preprocessing_id": preprocessing_id, "tickets": traces,
    }


reference_issues = {ticket["ticket_id"]: ticket["B"]["issue_type_id"] for ticket in replay["tickets"]}
alternate_issues = {ticket["ticket_id"]: ticket["A"]["issue_type_id"] for ticket in replay["tickets"]}
reference = run_pipeline(reference_transform, "v1", reference_issues)
candidate = run_pipeline(candidate_transform, "v2", reference_issues)
healthy = run_pipeline(healthy_transform, "v3", reference_issues)
restored = run_pipeline(reference_transform, "v1", reference_issues)
valid_remap = run_pipeline(valid_remap_transform, "v4", reference_issues)
if len(reference["tickets"]) != 200 or any(
    row["score"] != saved["B"]["score"]
    or row["recommend_automation"] != saved["B"]["recommend_automation"]
    for row, saved in zip(reference["tickets"], replay["tickets"], strict=True)
):
    raise ValueError("Reference preprocessing did not reproduce the saved Prompt B replay.")

# Opaque case IDs and traces are passed to the diagnostic without the expected findings.
cases = {
    "case-01": (reference, healthy, restored),
    "case-02": (reference, candidate, restored),
    "case-03": (reference, candidate, None),
    "case-04": (reference, valid_remap, restored),
}
findings = {
    case_id: diagnostic.diagnose_preprocessing(*traces, taxonomy)
    for case_id, traces in cases.items()
}

# COMMAND ----------

expected = {
    "case-01": "no_preprocessing_failure_detected",
    "case-02": "preprocessing_failure_supported",
    "case-03": "inconclusive",
    "case-04": "preprocessing_failure_supported",
}
validation = [
    {"case": case_id, "finding": result["finding"], "expected": expected[case_id],
     "matches_expected": result["finding"] == expected[case_id],
     "routes_changed": len(result["changed_routes"]) if "changed_routes" in result else None,
     "routes_restored": len(result["restored_routes"]) if "restored_routes" in result else None}
    for case_id, result in findings.items()
]
display(spark.createDataFrame(validation).orderBy("case"))
finding = findings["case-02"]
if "routing_errors" in finding:
    print("Routing errors before, during, and after restoration")
    print(finding["routing_errors"])

remap_finding = findings["case-04"]
print("Valid IDs replaced with other valid IDs")
print(json.dumps(remap_finding, indent=2))


# COMMAND ----------

# The decoy uses real alternative issue IDs on tickets whose saved routes agree.
# This deliberately constructed control has changed extraction outputs without a
# routing effect under the reference preprocessing. The diagnostic never sees this selection rule.
decoy_issues = reference_issues.copy()
for ticket in replay["tickets"]:
    a, b = ticket["A"], ticket["B"]
    if (
        a["status"] == b["status"] == "classified"
        and a["issue_type_id"] != b["issue_type_id"]
        and a["recommend_automation"] == b["recommend_automation"]
    ):
        decoy_issues[ticket["ticket_id"]] = a["issue_type_id"]
if decoy_issues == reference_issues:
    raise ValueError("The decoy needs a real change in extracted issue IDs.")

# Simulate an extraction regression that abstains on an issue family. The
# selection uses saved extraction outputs and never reads the outcome labels.
degraded_issues = {
    ticket_id: "unknown" if (issue or "").startswith("account_") else issue
    for ticket_id, issue in reference_issues.items()
}
competing_traces = {
    "reference": reference,
    "healthy": healthy,
    "preprocessing_only": candidate,
    "alternate_reference": run_pipeline(reference_transform, "v1", alternate_issues),
    "alternate_healthy": run_pipeline(healthy_transform, "v3", alternate_issues),
    "alternate_defective": run_pipeline(candidate_transform, "v2", alternate_issues),
    "decoy_reference": run_pipeline(reference_transform, "v1", decoy_issues),
    "decoy_healthy": run_pipeline(healthy_transform, "v3", decoy_issues),
    "decoy_defective": run_pipeline(candidate_transform, "v2", decoy_issues),
    "degraded_reference": run_pipeline(reference_transform, "v1", degraded_issues),
    "degraded_defective": run_pipeline(candidate_transform, "v2", degraded_issues),
}
if any(
    row["score"] != saved["A"]["score"]
    or row["recommend_automation"] != saved["A"]["recommend_automation"]
    for row, saved in zip(
        competing_traces["alternate_reference"]["tickets"], replay["tickets"], strict=True
    )
):
    raise ValueError("Reference preprocessing did not reproduce the saved Prompt A replay.")

# The tuple order defines the two controlled restorations, not the expected cause.
phase_names = ("reference", "incident", "restore_preprocessing", "restore_extraction")
competing_cases = {
    "comparison-01": ("reference", "decoy_defective", "decoy_reference", "preprocessing_only"),
    "comparison-02": ("reference", "alternate_healthy", "alternate_reference", "healthy"),
    "comparison-03": ("reference", "alternate_defective", "alternate_reference", "preprocessing_only"),
    "comparison-04": ("reference", "decoy_healthy", "decoy_reference", "healthy"),
    "comparison-05": ("reference", "alternate_defective", "alternate_reference", None),
    "comparison-06": ("reference", "degraded_defective", "degraded_reference", "preprocessing_only"),
}
competing_findings = {
    case_id: diagnostic.diagnose_competing_changes(
        {
            phase: competing_traces[trace_name]
            for phase, trace_name in zip(phase_names, trace_names) if trace_name is not None
        },
        taxonomy,
    )
    for case_id, trace_names in competing_cases.items()
}

missing_impact = [
    case_id for case_id, result in competing_findings.items()
    if result["finding"] != "inconclusive" and "impact" not in result
]
if missing_impact:
    raise RuntimeError(
        f"Completed cases are missing routing impact: {', '.join(missing_impact)}. "
        f"The notebook loaded {diagnostic.__file__}. Replace that workspace file "
        "with the latest diagnose_preprocessing.py, then run all cells again."
    )

# COMMAND ----------

competing_expected = {
    "comparison-01": "preprocessing_supported",
    "comparison-02": "extraction_supported",
    "comparison-03": "both_supported",
    "comparison-04": "no_routing_cause_supported",
    "comparison-05": "inconclusive",
    "comparison-06": "both_supported",
}
competing_validation = []
for case_id, result in competing_findings.items():
    pre = result.get("routing_changes_from_preprocessing", {})
    extract = result.get("routing_changes_from_extraction", {})
    competing_validation.append({
        "case": case_id,
        "finding": result["finding"],
        "expected": competing_expected[case_id],
        "matches_expected": result["finding"] == competing_expected[case_id],
        "changed_extraction_labels": len(result["extraction_labels_changed"]) if pre else None,
        "routes_changed_restoring_preprocessing": len(pre["incident_extraction"]) if pre else None,
        "routes_changed_restoring_extraction": len(extract["incident_preprocessing"]) if extract else None,
    })
display(spark.createDataFrame(competing_validation).orderBy("case"))

impact_table = []
for case_id, result in competing_findings.items():
    if "impact" not in result:
        continue
    impact = result["impact"]
    for stage, context, counts in (
        ("preprocessing", "reference extraction", impact["preprocessing"]["reference_extraction"]),
        ("preprocessing", "incident extraction", impact["preprocessing"]["incident_extraction"]),
        ("extraction", "reference preprocessing", impact["extraction"]["reference_preprocessing"]),
        ("extraction", "incident preprocessing", impact["extraction"]["incident_preprocessing"]),
        ("overall", "reference to incident", impact["overall"]),
    ):
        impact_table.append({"case": case_id, "stage": stage, "held_fixed": context, **counts})
print("Routing impact of each change. Positive net error changes mean more disagreements with the simulator.")
if impact_table:
    display(spark.createDataFrame(impact_table).orderBy("case", "stage", "held_fixed"))
else:
    print("No cases had enough evidence for a routing impact assessment.")

# Check fixture expectations after diagnosis. A correct cause label alone does
# not verify the direction, size, or overlap of the effects.
expected_impacts = {
    "comparison-03": {
        "routing_errors": {"reference": 45, "incident": 63, "restore_preprocessing": 44, "restore_extraction": 64},
        "preprocessing_net_reference": 19,
        "preprocessing_net_incident": 19,
        "preprocessing_routes_incident": 23,
        "extraction_net_reference": -1,
        "extraction_net_incident": -1,
        "extraction_routes_incident": 3,
        "extraction_introduced_incident": 1,
        "extraction_corrected_incident": 2,
        "overall_net": 18,
        "overlapping_tickets": 0,
        "interaction_net_errors": 0,
    },
    "comparison-06": {
        "routing_errors": {"reference": 45, "incident": 69, "restore_preprocessing": 53, "restore_extraction": 64},
        "preprocessing_net_reference": 19,
        "preprocessing_net_incident": 16,
        "preprocessing_routes_incident": 20,
        "extraction_net_reference": 8,
        "extraction_net_incident": 5,
        "extraction_routes_incident": 9,
        "overall_net": 24,
        "overlapping_tickets": 3,
        "interaction_net_errors": -3,
    },
}
impact_validation = []
for case_id, expected_impact in expected_impacts.items():
    result = competing_findings[case_id]
    measured = {}
    if "impact" in result:
        impact = result["impact"]
        pre = impact["preprocessing"]
        extraction = impact["extraction"]
        measured = {
            "routing_errors": result["routing_errors"],
            "preprocessing_net_reference": pre["reference_extraction"]["net_error_change"],
            "preprocessing_net_incident": pre["incident_extraction"]["net_error_change"],
            "preprocessing_routes_incident": pre["incident_extraction"]["routes_changed"],
            "extraction_net_reference": extraction["reference_preprocessing"]["net_error_change"],
            "extraction_net_incident": extraction["incident_preprocessing"]["net_error_change"],
            "extraction_routes_incident": extraction["incident_preprocessing"]["routes_changed"],
            "extraction_introduced_incident": extraction["incident_preprocessing"]["errors_introduced"],
            "extraction_corrected_incident": extraction["incident_preprocessing"]["errors_corrected"],
            "overall_net": impact["overall"]["net_error_change"],
            "overlapping_tickets": len(impact["overlap_with_other_stage_at_reference"]),
            "interaction_net_errors": impact["interaction_net_errors"],
        }
    for metric, expected_value in expected_impact.items():
        actual = measured.get(metric)
        impact_validation.append({
            "case": case_id,
            "check": metric,
            "expected": json.dumps(expected_value, sort_keys=True),
            "actual": json.dumps(actual, sort_keys=True),
            "matches_expected": actual == expected_value,
        })

print("Impact validation against known fixture outcomes")
display(spark.createDataFrame(impact_validation).orderBy("case", "check"))

# COMMAND ----------

# Draw disjoint cases from the original holdout, excluding all development tickets.
sample_path = RAW_VOLUME / "evaluation-sample.json"
pilot_path = RAW_VOLUME / "reviewed-rewrites.json"
prior_sample = json.loads(sample_path.read_bytes())
used = {row["ticket_id"] for group in prior_sample.values() for row in group}
used.update(row["ticket_id"] for row in json.loads(pilot_path.read_bytes()))
used.update(reference_issues)
eligible = [
    row for ticket_id, row in sorted(source.items())
    if ticket_id not in used and is_holdout(ticket_id)
    and row["issue_type_id"] in taxonomy and ticket_label(row["auto_resolved"]) is not None
]
BENCHMARK_SEED = 7189
TICKETS_PER_CASE = 16
conditions = ["valid_substitution", "invalid_feature", "healthy", "missing_evidence"] * 8
rng = random.Random(BENCHMARK_SEED)
rng.shuffle(conditions)
fresh_tickets = rng.sample(eligible, len(conditions) * TICKETS_PER_CASE)
allowed = sorted(taxonomy)
benchmark_cases = {}
benchmark_rows = []

for index, condition in enumerate(conditions):
    case_id = f"holdout-{index + 1:02d}"
    start = index * TICKETS_PER_CASE
    rows = fresh_tickets[start:start + TICKETS_PER_CASE]
    issue_ids = sorted({row["issue_type_id"] for row in rows})
    affected = rng.sample(issue_ids, min(len(issue_ids), rng.randint(3, 7)))

    # Use known issue IDs as controlled extractor inputs on these fresh tickets.
    # The fixture varies mappings without looking at routing scores or outcomes.
    substitutions = {}
    if condition in ("valid_substitution", "missing_evidence"):
        for issue in affected:
            alternatives = [value for value in allowed if value != issue]
            siblings = [value for value in alternatives if value.split("_", 1)[0] == issue.split("_", 1)[0]]
            substitutions[issue] = rng.choice((siblings or alternatives) if index % 2 else alternatives)
    elif condition == "invalid_feature":
        substitutions = {issue: issue.replace("_", "-") if index % 2 else None for issue in affected}

    def candidate_mapping(issue, product):
        return substitutions.get(issue, healthy_transform(issue, product))

    def trace(transform, version):
        return {
            "scorer_id": scorer_id,
            "preprocessing_id": version,
            "tickets": [score_ticket(row, row["issue_type_id"], transform) for row in rows],
        }

    base = trace(reference_transform, "v1")
    observed = trace(candidate_mapping, case_id)
    repair = trace(reference_transform, "v1")
    if condition == "missing_evidence":
        repair = None if index % 2 else {**repair, "tickets": repair["tickets"][1:]}
    result = diagnostic.diagnose_preprocessing(base, observed, repair, taxonomy)
    expected_finding = {
        "valid_substitution": "preprocessing_failure_supported",
        "invalid_feature": "preprocessing_failure_supported",
        "healthy": "no_preprocessing_failure_detected",
        "missing_evidence": "inconclusive",
    }[condition]
    benchmark_cases[case_id] = {
        "condition": condition, "substitutions": substitutions, "reference": base,
        "observed": observed, "restored": repair, "result": result,
    }
    benchmark_rows.append({
        "case": case_id, "condition": condition, "expected": expected_finding,
        "finding": result["finding"], "matches_expected": result["finding"] == expected_finding,
        "routes_changed": len(result["changed_routes"]) if "changed_routes" in result else None,
    })

benchmark_summary = []
for condition in sorted(set(conditions)):
    results = [row for row in benchmark_rows if row["condition"] == condition]
    benchmark_summary.append({
        "condition": condition, "cases": len(results),
        "correct_findings": sum(row["matches_expected"] for row in results),
        "failures_flagged": sum(row["finding"] == "preprocessing_failure_supported" for row in results),
        "inconclusive": sum(row["finding"] == "inconclusive" for row in results),
    })
failure_rows = [row for row in benchmark_rows if row["condition"] in ("valid_substitution", "invalid_feature")]
healthy_rows = [row for row in benchmark_rows if row["condition"] == "healthy"]
benchmark_metrics = {
    "failure_detection_rate": sum(row["finding"] == "preprocessing_failure_supported" for row in failure_rows) / len(failure_rows),
    "healthy_false_positive_rate": sum(row["finding"] == "preprocessing_failure_supported" for row in healthy_rows) / len(healthy_rows),
    "inconclusive_rate": sum(row["finding"] == "inconclusive" for row in benchmark_rows) / len(benchmark_rows),
}

if (
    not remap_finding.get("valid_substitution_ticket_ids") or remap_finding.get("newly_invalid_issue_ids")
    or not remap_finding.get("changed_routes")
    or remap_finding["changed_routes"] != remap_finding["restored_routes"]
):
    raise ValueError("The valid-ID substitution case did not demonstrate a recovered routing change.")
print("Held-out preprocessing benchmark. Each case uses different source tickets.")
display(spark.createDataFrame(benchmark_summary).orderBy("condition"))
print(benchmark_metrics)

# COMMAND ----------

username = spark.sql("SELECT current_user() AS username").first().username
experiment = mlflow.set_experiment(f"/Users/{username}/Model Autopsy/Prompt Comparison Runs")
with mlflow.start_run(experiment_id=experiment.experiment_id, run_name="preprocessing-investigation") as run:
    mlflow.log_params({
        "input_replay_run_id": REPLAY_RUN_ID,
        "input_replay_sha256": hashlib.sha256(replay_bytes).hexdigest(),
        "prompt": "B",
        "threshold": THRESHOLD,
        "injected_change": "replace underscores in issue IDs for Payment Gateway tickets",
    })
    mlflow.log_metric("case_checks_passed", sum(row["matches_expected"] for row in validation))
    mlflow.log_metric(
        "competing_cause_checks_passed", sum(row["matches_expected"] for row in competing_validation)
    )
    mlflow.log_metric("impact_checks_passed", sum(row["matches_expected"] for row in impact_validation))
    mlflow.log_metric("impact_checks_total", len(impact_validation))
    mlflow.log_metric("benchmark_correct", sum(row["matches_expected"] for row in benchmark_rows))
    mlflow.log_metric("benchmark_cases", len(benchmark_rows))
    mlflow.log_metrics({f"benchmark_{name}": value for name, value in benchmark_metrics.items()})
    mlflow.log_dict({
        "investigation_run_id": run.info.run_id, "source_replay_run_id": REPLAY_RUN_ID,
        "seed": BENCHMARK_SEED, "tickets_per_case": TICKETS_PER_CASE,
        "excluded_development_tickets": sorted(used), "allowed_issue_ids": allowed,
        "upstream_source": "Curated synthetic issue IDs used as known extractor inputs",
        "summary": benchmark_summary, "metrics": benchmark_metrics,
        "validation": benchmark_rows, "cases": benchmark_cases,
    }, "preprocessing-benchmark.json")
    mlflow.log_dict({
        "investigation_run_id": run.info.run_id,
        "source_replay_run_id": REPLAY_RUN_ID,
        "traces": competing_traces,
        "case_inputs": competing_cases,
        "phase_order": phase_names,
        "findings": competing_findings,
        "validation": competing_validation,
        "impact_table": impact_table,
        "impact_validation": impact_validation,
        "allowed_issue_ids": sorted(taxonomy),
    }, "competing-causes.json")
    mlflow.log_dict({
        "investigation_run_id": run.info.run_id,
        "source_replay_run_id": REPLAY_RUN_ID,
        "findings": findings,
        "validation": validation,
        "traces": {"reference": reference, "candidate": candidate, "healthy": healthy,
                   "restored": restored, "valid_remap": valid_remap},
        "case_inputs": {
            "case-01": ["reference", "healthy", "restored"],
            "case-02": ["reference", "candidate", "restored"],
            "case-03": ["reference", "candidate", None],
            "case-04": ["reference", "valid_remap", "restored"],
        },
        "allowed_issue_ids": sorted(taxonomy),
    }, "preprocessing-investigation.json")
    print(f"MLflow investigation run {run.info.run_id}")
    print("Artifacts: preprocessing-investigation.json, competing-causes.json, preprocessing-benchmark.json")
    if not all(row["matches_expected"] for row in [*validation, *competing_validation]):
        raise ValueError("At least one diagnostic finding differs from its known test condition.")
    if not all(row["matches_expected"] for row in impact_validation):
        raise ValueError("At least one routing impact check differs from its known test condition.")
