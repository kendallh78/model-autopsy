"""Audit issue-type sensitivity and queue-mix sensitivity on labeled tickets."""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path


THRESHOLD = 0.5
SMOOTHING = 20
COLUMNS = ("ticket_id", "auto_resolved", "issue_type_id", "product", "channel")
# Chosen before evaluating the held-out queue. Both groups remain represented.
SHIFT_GROUPS = {"security", "refunds"}


def load_csv(path):
    with open(path, newline="", encoding="utf-8") as source:
        yield from csv.DictReader(source)


def ticket_label(value):
    return {"yes": 1, "true": 1, "1": 1, "no": 0, "false": 0, "0": 0}.get(
        str(value).strip().lower()
    )


def is_holdout(ticket_id):
    digest = hashlib.sha256(str(ticket_id).encode()).digest()
    return int.from_bytes(digest[:4], "big") % 5 == 0


def fit_rates(rows, features, prior_for_key):
    totals = Counter()
    positives = Counter()
    for row, label in rows:
        key = tuple(row[field] for field in features)
        totals[key] += 1
        positives[key] += label
    return {
        key: (positives[key] + SMOOTHING * prior_for_key(key)) / (count + SMOOTHING)
        for key, count in totals.items()
    }


def results(entries):
    weight = sum(entry["weight"] for entry in entries)
    return {
        "positive_label_rate": sum(e["weight"] * e["label"] for e in entries) / weight,
        "metadata_only_error_rate": sum(
            e["weight"] * (e["metadata_decision"] != e["label"]) for e in entries
        ) / weight,
        "reference_issue_type_error_rate": sum(
            e["weight"] * (e["issue_decision"] != e["label"]) for e in entries
        ) / weight,
        "reference_issue_type_false_automation_rate_all_tickets": sum(
            e["weight"] * (e["issue_decision"] == 1 and e["label"] == 0)
            for e in entries
        ) / weight,
        "simulated_sibling_substitution_flip_rate": sum(
            e["weight"] * e["sibling_substitution_flips_decision"] for e in entries
        ) / weight,
        "metadata_vs_reference_decision_flip_rate": sum(
            e["weight"] * (e["metadata_decision"] != e["issue_decision"])
            for e in entries
        ) / weight,
    }


def evaluate(rows):
    splits = defaultdict(list)
    seen = set()
    excluded = 0
    for row in rows:
        ticket_id = str(row["ticket_id"]).strip()
        if not ticket_id or row["ticket_id"] is None or ticket_id in seen:
            raise ValueError(f"Missing or duplicate ticket ID: {ticket_id!r}")
        seen.add(ticket_id)
        label = ticket_label(row["auto_resolved"])
        if label is None:
            raw_label = str(row["auto_resolved"]).strip().lower()
            if raw_label not in {"", "none", "null", "nan"}:
                raise ValueError(f"Unexpected auto_resolved label: {raw_label!r}")
            excluded += 1
            continue
        if not row["issue_type_id"]:
            raise ValueError(f"Missing reference issue type for ticket {ticket_id}")
        splits[is_holdout(ticket_id)].append((row, label))

    train, holdout = splits[False], splits[True]
    if not train or not holdout:
        raise ValueError("The sample must contain both training and held-out labels.")
    prior = sum(label for _, label in train) / len(train)
    metadata_fields = ("product", "channel")
    metadata = fit_rates(train, metadata_fields, lambda key: prior)
    issue_rates = fit_rates(train, ("issue_type_id",), lambda key: prior)
    issue_fields = (*metadata_fields, "issue_type_id")
    joint_rates = fit_rates(
        train,
        issue_fields,
        lambda key: issue_rates.get((key[-1],), metadata.get(key[:-1], prior)),
    )
    sibling_counts = defaultdict(Counter)
    for row, _ in train:
        issue = row["issue_type_id"]
        sibling_counts[issue.split("_", 1)[0]][issue] += 1
    sibling_rank = {
        prefix: sorted(counts, key=lambda issue: (-counts[issue], issue))[:2]
        for prefix, counts in sibling_counts.items()
    }

    train_errors = Counter()
    train_counts = Counter()
    for row, label in train:
        prefix = row["issue_type_id"].split("_", 1)[0]
        score = joint_rates[tuple(row[field] for field in issue_fields)]
        train_counts[prefix] += 1
        train_errors[prefix] += (score >= THRESHOLD) != label
    eligible_prefixes = [prefix for prefix in train_counts if train_counts[prefix] >= 100]
    if not eligible_prefixes:
        raise ValueError("No issue group has at least 100 training labels.")
    hardest_prefix = max(
        eligible_prefixes, key=lambda prefix: (train_errors[prefix] / train_counts[prefix], prefix)
    )

    entries = []
    for row, label in holdout:
        issue = row["issue_type_id"]
        metadata_key = tuple(row[field] for field in metadata_fields)
        metadata_score = metadata.get(metadata_key, prior)
        issue_score = joint_rates.get(
            (*metadata_key, issue), issue_rates.get((issue,), metadata_score)
        )
        prefix = issue.split("_", 1)[0]
        alternate = next(
            (candidate for candidate in sibling_rank.get(prefix, []) if candidate != issue),
            issue,
        )
        alternate_score = joint_rates.get(
            (*metadata_key, alternate), issue_rates.get((alternate,), metadata_score)
        )
        entries.append({
            "label": label,
            "metadata_decision": int(metadata_score >= THRESHOLD),
            "issue_decision": int(issue_score >= THRESHOLD),
            "issue_prefix": prefix,
            "shifted_group": prefix in SHIFT_GROUPS,
            "sibling_substitution_flips_decision": (
                (issue_score >= THRESHOLD) != (alternate_score >= THRESHOLD)
            ),
            "weight": 1,
        })

    group_count = sum(entry["shifted_group"] for entry in entries)
    if group_count in {0, len(entries)}:
        raise ValueError("The holdout must include shifted and unshifted issue groups.")
    reference = results(entries)
    shifted = results([
        dict(entry, weight=3 if entry["shifted_group"] else 1) for entry in entries
    ])
    difficult_mix = results([
        dict(entry, weight=3 if entry["issue_prefix"] == hardest_prefix else 1)
        for entry in entries
    ])
    return {
        "training_selected_shift": {
            "issue_prefix": hardest_prefix,
            "holdout_count": sum(e["issue_prefix"] == hardest_prefix for e in entries),
            "reference_issue_type_error_rate": difficult_mix["reference_issue_type_error_rate"],
            "error_change_percentage_points": 100 * (
                difficult_mix["reference_issue_type_error_rate"]
                - reference["reference_issue_type_error_rate"]
            ),
        },
        "train_labels": len(train),
        "holdout_labels": len(holdout),
        "missing_outcomes_excluded": excluded,
        "threshold": THRESHOLD,
        "shifted_issue_prefixes": sorted(SHIFT_GROUPS),
        "shift_weight_multiplier": 3,
        "shifted_group_holdout_count": group_count,
        "reference_mix": reference,
        "incident_mix": shifted,
        "mix_change_issue_type_error_percentage_points": 100 * (
            shifted["reference_issue_type_error_rate"]
            - reference["reference_issue_type_error_rate"]
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="Sample from the with_ai configuration")
    args = parser.parse_args()
    print(json.dumps(evaluate(load_csv(args.csv)), indent=2))
