"""Đo quyết định trên các phản hồi mới nhất. Không gọi model và không ghi đè cấu hình."""
import json
from collections import Counter
from copy import deepcopy

from . import editorial_contract, scoring

REVIEWS = """
SELECT a.id, a.input_snapshot, a.result, v.verdict, v.note
FROM ai_assessments a
JOIN posts p ON p.id = a.post_id AND p.data_version = a.data_version
JOIN ai_reviews v ON v.id = (SELECT max(id) FROM ai_reviews WHERE assessment_id = a.id)
WHERE a.id = (SELECT max(id) FROM ai_assessments WHERE post_id = p.id)
  AND v.verdict IN ('correct', 'incorrect')
ORDER BY a.id
"""


def metrics(rows):
    counts = Counter()
    for expected, decision in rows:
        predicted = decision == "ALERT"
        if decision == "CONTEXT_REVIEW":
            counts["deferred"] += 1
        if predicted:
            counts["tp" if expected else "fp"] += 1
        else:
            counts["fn" if expected else "tn"] += 1
    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    return {
        "labeled": len(rows),
        "true_positives": tp,
        "false_positives": fp,
        "missed": fn,
        "deferred": counts["deferred"],
        "precision": round(tp / (tp + fp), 4) if tp + fp else None,
        "recall": round(tp / (tp + fn), 4) if tp + fn else None,
        "f1": round(2 * tp / (2 * tp + fp + fn), 4) if tp + fp + fn else None,
    }


def report(db):
    plan = editorial_contract.load()
    policy = plan["rules"]["scoring"]
    current = policy["thresholds"]
    original, examples, unmatched, comments = [], [], [], []
    mistakes = Counter()
    skipped = 0
    for _, raw, saved, verdict, note in db.execute(REVIEWS):
        result = json.loads(saved)
        score = result.get("scoring", {})
        if score.get("rules_sha256") != plan["rules_sha256"]:
            skipped += 1
            continue
        decision = result["alert"]["decision"]
        if decision == "CONTEXT_REVIEW" and note not in {"Nên cảnh báo", "Bình thường"}:
            skipped += 1
            continue
        expected = (decision == "ALERT") == (verdict == "correct")
        row = (expected, decision)
        original.append(row)
        if score["exception"]:
            unmatched.append(row)
        if score["finding"]:
            item = result["findings"][score["finding"] - 1]
            if item["score"]["comment_bonus"]:
                comments.append(row)
            if (decision == "ALERT") != expected:
                mistakes[item["rule"]] += 1
        elif expected:
            mistakes["missing_finding"] += 1
        examples.append((json.loads(raw), result, expected))

    baseline = metrics(original)
    result = {
        "version": policy["version"], "rules_sha256": plan["rules_sha256"],
        "skipped_other_versions_or_ambiguous": skipped,
        "reviewed_sample_only": True, "current": baseline,
        "unmatched_quotes": metrics(unmatched), "comment_bonus": metrics(comments),
        "errors_by_rule": dict(mistakes), "thresholds": current,
        "candidates": [], "proposal": None, "requires_approval": True,
    }
    if not examples:
        return result
    for name in ("risk", "confidence", "coverage", "without_quote"):
        for delta in (-5, 5):
            limits = {**current, name: current[name] + delta}
            try:
                scoring.Thresholds.model_validate(limits)
            except ValueError:
                continue
            trial = deepcopy(plan)
            trial["rules"]["scoring"]["thresholds"] = limits
            predictions = [
                (expected, scoring.apply(deepcopy(value), context, trial)["alert"]["decision"])
                for context, value, expected in examples
            ]
            candidate = metrics(predictions)
            if candidate != baseline:
                result["candidates"].append({"thresholds": limits, "metrics": candidate})

    # Không đề xuất chỉ vì đã ẩn hàng loạt cảnh báo đúng.
    eligible = [
        c for c in result["candidates"]
        if c["metrics"]["false_positives"] < baseline["false_positives"]
        and c["metrics"]["missed"] <= baseline["missed"]
    ]
    if eligible and baseline["labeled"] >= 30 and len({r[0] for r in original}) == 2:
        result["proposal"] = min(eligible, key=lambda c: c["metrics"]["false_positives"])
    return result
