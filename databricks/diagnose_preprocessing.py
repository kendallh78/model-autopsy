"""Diagnose issue-ID preprocessing from paired pipeline evidence."""

from collections.abc import Mapping


TRACE_FIELDS = {
    "ticket_id", "extracted_issue_id", "product", "channel", "feature_issue_id",
    "recommend_automation", "simulated_auto_resolved",
}


def index_trace(trace):
    by_ticket = {}
    for row in trace["tickets"]:
        if not isinstance(row, Mapping) or not TRACE_FIELDS <= row.keys():
            raise ValueError("A ticket trace is missing required fields.")
        ticket_id = row["ticket_id"]
        if type(ticket_id) is not int or ticket_id in by_ticket:
            raise ValueError("A trace contains an invalid or duplicate ticket ID.")
        if type(row["recommend_automation"]) is not bool or row["simulated_auto_resolved"] not in (0, 1):
            raise ValueError("A trace is missing a routing decision or reference outcome.")
        for field in ("extracted_issue_id", "feature_issue_id"):
            if row[field] is not None and not isinstance(row[field], str):
                raise ValueError("Issue IDs must be strings or null.")
        by_ticket[ticket_id] = row
    if not by_ticket:
        raise ValueError("A trace contains no tickets.")
    return by_ticket


def diagnose_preprocessing(reference, observed, restored, taxonomy):
    """Check a reference run, an observed run, and a replay restoring preprocessing alone."""
    if not all(isinstance(trace, Mapping) for trace in (reference, observed, restored)):
        return {"finding": "inconclusive", "reason": "Reference, observed, and restoration traces are required."}

    scorer = reference.get("scorer_id")
    if not scorer or any(trace.get("scorer_id") != scorer for trace in (observed, restored)):
        return {"finding": "inconclusive", "reason": "The same downstream classifier and threshold must be verified."}
    if not observed.get("preprocessing_id"):
        return {"finding": "inconclusive", "reason": "The observed preprocessing version is missing."}
    if not reference.get("preprocessing_id") or restored.get("preprocessing_id") != reference["preprocessing_id"]:
        return {"finding": "inconclusive", "reason": "The replay must use the reference preprocessing version."}

    allowed_issues = set(taxonomy)
    if not allowed_issues or allowed_issues.intersection({None, "unknown"}):
        raise ValueError("Supply the classifier's allowed issue IDs, excluding fallback values.")
    try:
        ref, current, replay = map(index_trace, (reference, observed, restored))
    except (KeyError, TypeError, ValueError) as error:
        return {"finding": "inconclusive", "reason": f"Unusable trace: {error}"}
    if ref.keys() != current.keys() or ref.keys() != replay.keys():
        return {"finding": "inconclusive", "reason": "The three traces do not cover the same tickets."}

    input_fields = ("extracted_issue_id", "product", "channel", "simulated_auto_resolved")
    invalidated = []
    valid_substitutions = []
    restored_features = []
    changed_routes = []
    restored_routes = []
    unexplained = set()
    for ticket_id, baseline in ref.items():
        candidate, retest = current[ticket_id], replay[ticket_id]
        if any(baseline[field] != row[field] for row in (candidate, retest) for field in input_fields):
            return {"finding": "inconclusive", "reason": "Upstream outputs, metadata, or labels changed across the replay."}
        baseline_feature = baseline["feature_issue_id"]
        observed_feature = candidate["feature_issue_id"]
        baseline_route = baseline["recommend_automation"]
        observed_route = candidate["recommend_automation"]
        replay_matches = (
            retest["feature_issue_id"] == baseline_feature
            and retest["recommend_automation"] == baseline_route
        )
        changed_valid_input = (
            baseline["extracted_issue_id"] in allowed_issues
            and baseline_feature == baseline["extracted_issue_id"]
            and observed_feature != baseline_feature
        )
        if not replay_matches or (
            not changed_valid_input
            and (observed_feature != baseline_feature or observed_route != baseline_route)
        ):
            unexplained.add(ticket_id)
        if changed_valid_input:
            affected = valid_substitutions if observed_feature in allowed_issues else invalidated
            affected.append(ticket_id)
            if retest["feature_issue_id"] == baseline_feature:
                restored_features.append(ticket_id)
        if observed_route != baseline_route:
            changed_routes.append(ticket_id)
            if retest["recommend_automation"] == baseline_route:
                restored_routes.append(ticket_id)

    if unexplained:
        finding = "inconclusive"
        reason = "Restoring preprocessing did not account for all observed differences."
    elif invalidated or valid_substitutions:
        finding = "preprocessing_failure_supported"
        reason = "Preprocessing changed valid extracted issue IDs. The reference replay recovered those IDs and any affected routes."
    else:
        finding = "no_preprocessing_failure_detected"
        reason = "The matched runs produced the same features and routing decisions."

    return {
        "finding": finding,
        "reason": reason,
        "tickets": len(ref),
        "newly_invalid_issue_ids": sorted(invalidated),
        "valid_substitution_ticket_ids": sorted(valid_substitutions),
        "restored_issue_ids": sorted(restored_features),
        "changed_routes": sorted(changed_routes),
        "restored_routes": sorted(restored_routes),
        "unexplained_ticket_ids": sorted(unexplained),
        "routing_errors": {
            phase: sum(row["recommend_automation"] != row["simulated_auto_resolved"] for row in trace.values())
            for phase, trace in (("reference", ref), ("observed", current), ("restored", replay))
        },
    }


def routing_impact(before, after):
    introduced, corrected = 0, 0
    for ticket_id, old in before.items():
        new = after[ticket_id]
        label = old["simulated_auto_resolved"]
        old_error = old["recommend_automation"] != label
        new_error = new["recommend_automation"] != label
        introduced += new_error and not old_error
        corrected += old_error and not new_error
    return {
        "routes_changed": introduced + corrected,
        "errors_introduced": introduced,
        "errors_corrected": corrected,
        "net_error_change": introduced - corrected,
    }


def diagnose_competing_changes(traces, taxonomy):
    """Attribute routing changes by comparing both repairs on the same tickets."""
    required = ("reference", "incident", "restore_preprocessing", "restore_extraction")
    if any(not isinstance(traces.get(phase), Mapping) for phase in required):
        return {"finding": "inconclusive", "reason": "Both single-stage restoration runs are required."}

    reference, incident, repair_pre, repair_extract = (traces[phase] for phase in required)
    if reference.get("scorer_id") != incident.get("scorer_id"):
        return {"finding": "inconclusive", "reason": "The downstream classifier or threshold changed."}
    if (
        reference.get("preprocessing_id") != repair_pre.get("preprocessing_id")
        or incident.get("preprocessing_id") != repair_extract.get("preprocessing_id")
    ):
        return {"finding": "inconclusive", "reason": "Restoration traces use the wrong preprocessing versions."}

    # Each comparison holds the upstream outputs fixed; the existing check also
    # verifies the classifier, matched inputs, and class of preprocessing fault.
    pre_reference_inputs = diagnose_preprocessing(reference, repair_extract, reference, taxonomy)
    pre_incident_inputs = diagnose_preprocessing(repair_pre, incident, repair_pre, taxonomy)
    for check in (pre_reference_inputs, pre_incident_inputs):
        if check["finding"] == "inconclusive":
            return check

    ref, current, fixed_pre, fixed_extract = map(
        index_trace, (reference, incident, repair_pre, repair_extract)
    )
    if ref.keys() != current.keys():
        return {"finding": "inconclusive", "reason": "The reference and incident use different tickets."}
    fixed_fields = ("product", "channel", "simulated_auto_resolved")
    extraction_labels_changed = []
    extraction_route_changes = {"reference_preprocessing": [], "incident_preprocessing": []}
    for ticket_id, before in ref.items():
        after = current[ticket_id]
        if any(before[field] != after[field] for field in fixed_fields):
            return {"finding": "inconclusive", "reason": "Non-extraction inputs or reference outcomes changed."}
        upstream_changed = before["extracted_issue_id"] != after["extracted_issue_id"]
        if upstream_changed:
            extraction_labels_changed.append(ticket_id)

        extraction_pairs = (
            ("reference_preprocessing", before, fixed_pre[ticket_id]),
            ("incident_preprocessing", fixed_extract[ticket_id], after),
        )
        for context, left, right in extraction_pairs:
            feature_changed = left["feature_issue_id"] != right["feature_issue_id"]
            route_changed = left["recommend_automation"] != right["recommend_automation"]
            if (feature_changed and not upstream_changed) or (route_changed and not feature_changed):
                return {"finding": "inconclusive", "reason": "A change is unexplained by the isolated stage."}
            if route_changed:
                extraction_route_changes[context].append(ticket_id)

    for context in extraction_route_changes:
        extraction_route_changes[context].sort()
    preprocessing_route_changes = {
        "reference_extraction": pre_reference_inputs["changed_routes"],
        "incident_extraction": pre_incident_inputs["changed_routes"],
    }
    preprocessing_effect = any(preprocessing_route_changes.values())
    extraction_effect = any(extraction_route_changes.values())
    overall = routing_impact(ref, current)
    preprocessing_impact = {
        "reference_extraction": routing_impact(ref, fixed_extract),
        "incident_extraction": routing_impact(fixed_pre, current),
    }
    extraction_impact = {
        "reference_preprocessing": routing_impact(ref, fixed_pre),
        "incident_preprocessing": routing_impact(fixed_extract, current),
    }
    overlap = sorted(
        set(preprocessing_route_changes["reference_extraction"])
        & set(extraction_route_changes["reference_preprocessing"])
    )
    return {
        "finding": {
            (False, False): "no_routing_cause_supported",
            (True, False): "preprocessing_supported",
            (False, True): "extraction_supported",
            (True, True): "both_supported",
        }[(preprocessing_effect, extraction_effect)],
        "tickets": len(ref),
        "extraction_labels_changed": sorted(extraction_labels_changed),
        "preprocessing_invalidated_ids": pre_incident_inputs["newly_invalid_issue_ids"],
        "preprocessing_valid_substitution_ticket_ids": pre_incident_inputs["valid_substitution_ticket_ids"],
        "routing_changes_from_preprocessing": preprocessing_route_changes,
        "routing_changes_from_extraction": extraction_route_changes,
        "impact": {
            "overall": overall,
            "preprocessing": preprocessing_impact,
            "extraction": extraction_impact,
            "overlap_with_other_stage_at_reference": overlap,
            "interaction_net_errors": (
                overall["net_error_change"]
                - preprocessing_impact["reference_extraction"]["net_error_change"]
                - extraction_impact["reference_preprocessing"]["net_error_change"]
            ),
        },
        "routing_errors": {
            phase: sum(row["recommend_automation"] != row["simulated_auto_resolved"] for row in rows.values())
            for phase, rows in zip(required, (ref, current, fixed_pre, fixed_extract))
        },
    }
