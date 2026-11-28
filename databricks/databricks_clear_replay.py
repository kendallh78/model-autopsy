# Databricks notebook source
# MAGIC %md
# MAGIC # Model Autopsy routing replay
# MAGIC Reproduce the four prompt-by-queue comparisons from the saved 200-ticket run.
# MAGIC Inspect extraction errors, routing errors by issue family, and uncertainty.
# MAGIC Import this notebook beside `pilot.py`. It uses the reviewed worksheet and
# MAGIC Parquet already in the `raw` volume. Run all cells, then download
# MAGIC `browser-replay.json` from the new MLflow run's Artifacts tab.

# COMMAND ----------

from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random

import mlflow
from pyspark.sql import functions as F

from pilot import COLUMNS, THRESHOLD, fit_rates, is_holdout, ticket_label

RAW_VOLUME = Path("/Volumes/workspace/model_autopsy/raw")
SOURCE_RUN_ID = "5d62757108f0482892e383d9c63dfa17"
WORKSHEET_NAME = "evaluation-clear-reviewed.json"
PROMPTS = {"a_best_match": "A", "b_allow_unknown": "B"}
MIX_WEIGHTS = {"as_sampled": 1, "performance_heavy": 3}
BOOTSTRAP_DRAWS = 10_000

artifact_path = mlflow.artifacts.download_artifacts(
    artifact_uri=f"runs:/{SOURCE_RUN_ID}/prompt-results.json"
)
artifact_bytes = Path(artifact_path).read_bytes()
artifact = json.loads(artifact_bytes)
worksheet_bytes = (RAW_VOLUME / WORKSHEET_NAME).read_bytes()
worksheet_hash = hashlib.sha256(worksheet_bytes).hexdigest()
if artifact["worksheet_file"] != WORKSHEET_NAME or artifact["worksheet_sha256"] != worksheet_hash:
    raise ValueError("The reviewed worksheet does not match the saved MLflow run.")

worksheet = json.loads(worksheet_bytes)
if len(worksheet) != 200 or len({row["ticket_id"] for row in worksheet}) != 200:
    raise ValueError("Expected the complete reviewed worksheet with 200 unique tickets.")

predictions = {}
for prediction in artifact["predictions"]:
    ticket_id = prediction["ticket_id"]
    prompt = PROMPTS[prediction["prompt_version"]]
    pair = predictions.setdefault(ticket_id, {})
    if prompt in pair:
        raise ValueError(f"Duplicate prediction for ticket {ticket_id}, prompt {prompt}.")
    pair[prompt] = prediction
if predictions.keys() != {row["ticket_id"] for row in worksheet} or any(
    pair.keys() != {"A", "B"} for pair in predictions.values()
):
    raise ValueError("Expected exactly one prediction from each prompt for every worksheet ticket.")

# COMMAND ----------

# Rebuild the classifier from the same deterministic training cohort as the pilot.
parquet_path = RAW_VOLUME / "train-00000-of-00001.parquet"
sample = (
    spark.read.parquet(str(parquet_path))
    .select(*COLUMNS)
    .orderBy(F.sha2(F.col("ticket_id").cast("string"), 256), F.col("ticket_id"))
    .limit(20_000)
    .collect()
)
source_rows = {row["ticket_id"]: row.asDict() for row in sample}
training = []
for row in source_rows.values():
    label = ticket_label(row["auto_resolved"])
    if not is_holdout(row["ticket_id"]) and label is not None:
        training.append((row, label))
if len(source_rows) != 20_000 or len(training) != 14_340:
    raise ValueError("The Parquet file did not reproduce the original pilot training cohort.")

prior = sum(label for _, label in training) / len(training)
metadata_fields = ("product", "channel")
metadata_rates = fit_rates(training, metadata_fields, lambda key: prior)
issue_rates = fit_rates(training, ("issue_type_id",), lambda key: prior)
joint_rates = fit_rates(
    training,
    (*metadata_fields, "issue_type_id"),
    lambda key: issue_rates.get((key[-1],), metadata_rates.get(key[:-1], prior)),
)
allowed_issues = set(artifact["issue_types"])

# COMMAND ----------


def route(prediction, metadata_key, reference_label):
    status = prediction["status"]
    issue = prediction["predicted_issue_type_id"]
    if status == "classified" and issue in allowed_issues:
        score = joint_rates.get(
            (*metadata_key, issue),
            issue_rates.get((issue,), metadata_rates.get(metadata_key, prior)),
        )
    elif (status, issue) in {("invalid", None), ("abstained", "unknown")}:
        score = None
    else:
        raise ValueError(f"Invalid prediction record for ticket {prediction['ticket_id']}.")
    automate = score is not None and score >= THRESHOLD
    return {
        "issue_type_id": issue,
        "status": status,
        "score": score,
        "recommend_automation": automate,
        "decision_error": int(automate) != reference_label,
    }


tickets = []
for reference in worksheet:
    ticket_id = reference["ticket_id"]
    source = source_rows.get(ticket_id)
    issue = reference["issue_type_id"]
    label = reference["auto_resolved"]
    if (
        source is None or not is_holdout(ticket_id) or label not in (0, 1)
        or source["issue_type_id"] != issue or ticket_label(source["auto_resolved"]) != label
    ):
        raise ValueError(f"Ticket {ticket_id} failed the held-out source and label check.")

    metadata_key = tuple(source[field] for field in metadata_fields)
    a = route(predictions[ticket_id]["A"], metadata_key, label)
    b = route(predictions[ticket_id]["B"], metadata_key, label)
    tickets.append({
        "ticket_id": ticket_id,
        "rewritten_description": reference["rewritten_description"],
        "reference_issue_type_id": issue,
        "simulated_auto_resolved": label,
        "performance_ticket": issue.startswith("performance_"),
        "A": a,
        "B": b,
    })

summary = []
for mix, performance_weight in MIX_WEIGHTS.items():
    weights = [performance_weight if ticket["performance_ticket"] else 1 for ticket in tickets]
    total = sum(weights)
    for prompt in ("A", "B"):
        errors = sum(
            weight * ticket[prompt]["decision_error"] for ticket, weight in zip(tickets, weights)
        )
        summary.append({
            "mix": mix,
            "prompt": prompt,
            "performance_weight": performance_weight,
            "weighted_errors": errors,
            "total_weight": total,
            "decision_error_rate": errors / total,
        })

display(spark.createDataFrame(summary).orderBy("mix", "prompt"))
changed = [
    ticket for ticket in tickets
    if ticket["A"]["recommend_automation"] != ticket["B"]["recommend_automation"]
]
print(f"{len(changed)}/{len(tickets)} routing recommendations changed.")

# COMMAND ----------

extraction = []
confusions = Counter()
families = defaultdict(list)
for ticket in tickets:
    family = ticket["reference_issue_type_id"].split("_", 1)[0]
    families[family].append(ticket)

for prompt in ("A", "B"):
    status_counts = Counter(ticket[prompt]["status"] for ticket in tickets)
    correct = 0
    for ticket in tickets:
        reference = ticket["reference_issue_type_id"]
        prediction = ticket[prompt]
        predicted = prediction["issue_type_id"]
        if prediction["status"] == "classified" and predicted == reference:
            correct += 1
        else:
            confusions[(prompt, reference, predicted or "invalid", prediction["status"])] += 1
    extraction.append({
        "prompt": prompt,
        "tickets": len(tickets),
        "exact_issue_matches": correct,
        "exact_issue_match_rate": correct / len(tickets),
        "abstentions": status_counts["abstained"],
        "invalid_outputs": status_counts["invalid"],
    })

extraction_errors = [
    {"prompt": prompt, "reference_issue_type": reference, "output": output,
     "status": status, "tickets": count}
    for (prompt, reference, output, status), count in confusions.most_common()
]
family_results = []
for family, group in sorted(families.items()):
    for prompt in ("A", "B"):
        routing_errors = sum(ticket[prompt]["decision_error"] for ticket in group)
        family_results.append({
            "issue_family": family,
            "prompt": prompt,
            "tickets": len(group),
            "exact_issue_matches": sum(
                ticket[prompt]["issue_type_id"] == ticket["reference_issue_type_id"] for ticket in group
            ),
            "routing_errors": routing_errors,
            "routing_error_rate": routing_errors / len(group),
        })

print("Extraction accuracy across all 200 tickets")
display(spark.createDataFrame(extraction).orderBy("prompt"))
print("Extraction mistakes and abstentions")
if extraction_errors:
    display(spark.createDataFrame(extraction_errors).orderBy(F.desc("tickets"), "prompt", "reference_issue_type"))
else:
    print("Both prompts matched every reference issue type.")
print("Ticket-level routing errors grouped by reference issue family")
display(spark.createDataFrame(family_results).orderBy("issue_family", "prompt"))

# COMMAND ----------

def paired_effects(rows):
    a, b, heavy_a, heavy_b, heavy_total = 0, 0, 0, 0, 0
    for row in rows:
        weight = MIX_WEIGHTS["performance_heavy"] if row["performance_ticket"] else 1
        error_a = row["A"]["decision_error"]
        error_b = row["B"]["decision_error"]
        a += error_a
        b += error_b
        heavy_a += error_a * weight
        heavy_b += error_b * weight
        heavy_total += weight
    usual_a, usual_b = a / len(rows), b / len(rows)
    changed_a, changed_b = heavy_a / heavy_total, heavy_b / heavy_total
    mix_a, mix_b = changed_a - usual_a, changed_b - usual_b
    return {
        "prompt_as_sampled": 100 * (usual_b - usual_a),
        "prompt_performance_heavy": 100 * (changed_b - changed_a),
        "mix_A": 100 * mix_a,
        "mix_B": 100 * mix_b,
        "interaction": 100 * (mix_b - mix_a),
    }


# Resample paired tickets, keeping both predictions and the source label together.
estimates = paired_effects(tickets)
bootstrap = {effect: [] for effect in estimates}
rng = random.Random(29)
for _ in range(BOOTSTRAP_DRAWS):
    for effect, estimate in paired_effects(rng.choices(tickets, k=len(tickets))).items():
        bootstrap[effect].append(estimate)

effects = []
for effect, estimate in estimates.items():
    draws = sorted(bootstrap[effect])
    effects.append({
        "effect": effect,
        "estimate_percentage_points": estimate,
        "lower_95_percentage_points": draws[int(0.025 * len(draws)) - 1],
        "upper_95_percentage_points": draws[int(0.975 * len(draws)) - 1],
    })

print("Paired 95% intervals, conditional on these saved model outputs")
display(spark.createDataFrame(effects))

# COMMAND ----------

username = spark.sql("SELECT current_user() AS username").first().username
experiment = mlflow.set_experiment(f"/Users/{username}/Model Autopsy/Prompt Comparison Runs")
with mlflow.start_run(
    experiment_id=experiment.experiment_id, run_name="clear-routing-replay-200-tickets"
) as run:
    mlflow.log_params({
        "input_prediction_run_id": SOURCE_RUN_ID,
        "worksheet_sha256": worksheet_hash,
        "tickets": len(tickets),
        "training_tickets": len(training),
        "threshold": THRESHOLD,
        "fallback": "human review for unknown or invalid",
        "bootstrap_draws": BOOTSTRAP_DRAWS,
        "performance_ticket_weight": MIX_WEIGHTS["performance_heavy"],
    })
    mlflow.log_metrics({
        f"{row['mix']}_{row['prompt']}_decision_error_rate": row["decision_error_rate"]
        for row in summary
    })
    mlflow.log_metric("routing_changes", len(changed))
    mlflow.log_metrics({f"prompt_{row['prompt']}_exact_issue_match_rate": row["exact_issue_match_rate"] for row in extraction})
    mlflow.log_dict({
        "replay_run_id": run.info.run_id,
        "input_prediction_run_id": SOURCE_RUN_ID,
        "predictions_sha256": hashlib.sha256(artifact_bytes).hexdigest(),
        "worksheet": WORKSHEET_NAME,
        "worksheet_sha256": worksheet_hash,
        "model": artifact["model"],
        "threshold": THRESHOLD,
        "fallback": "human review for unknown or invalid",
        "comparisons": summary,
        "extraction": extraction,
        "extraction_errors": extraction_errors,
        "issue_families": family_results,
        "effects_pp": effects,
        "tickets": tickets,
    }, "browser-replay.json")
    print(f"MLflow replay run {run.info.run_id}")
    print("Artifact: browser-replay.json")
