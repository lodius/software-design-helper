"""Score human-adjudicated review reports against an evaluation labels file."""

import argparse
import hashlib
import json
import sys


class EvaluationError(Exception):
    pass


def report_fingerprint(report):
    """Hash a report's content, ignoring finding dispositions that reviewers may edit."""
    if not isinstance(report, dict) or not isinstance(report.get("findings"), list):
        raise EvaluationError("Report must contain a findings array.")
    content = dict(report)
    for key in ("findings", "set_findings"):
        items = report.get(key, [])
        if not isinstance(items, list):
            raise EvaluationError("Report {} must be an array.".format(key))
        if key in report:
            content[key] = [
                {k: v for k, v in item.items() if k != "status"} if isinstance(item, dict) else item
                for item in items
            ]
    canonical = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _unique_ids(values, label, key="id"):
    if not isinstance(values, list):
        raise EvaluationError("{} must be an array.".format(label))
    result = {}
    for item in values:
        if not isinstance(item, dict) or not isinstance(item.get(key), str) or not item[key].strip():
            raise EvaluationError("{} entries must have a non-empty '{}'.".format(label, key))
        if item[key] in result:
            raise EvaluationError("{} contains duplicate ID {}.".format(label, item[key]))
        result[item[key]] = item
    return result


def score_evaluation(report, labels):
    if not isinstance(report, dict) or not isinstance(labels, dict) or type(labels.get("schema_version")) is not int or labels["schema_version"] != 1:
        raise EvaluationError("Provide a review report and evaluation labels with schema_version 1.")

    expected_fingerprint = labels.get("report_fingerprint")
    if not isinstance(expected_fingerprint, str) or not expected_fingerprint:
        raise EvaluationError("Labels must include the report_fingerprint of the report they adjudicate "
                              "(print it with --fingerprint).")
    if expected_fingerprint != report_fingerprint(report):
        raise EvaluationError("Labels were created for a different report (fingerprint mismatch).")

    actual = _unique_ids(report.get("findings"), "Report findings")
    expected = _unique_ids(labels.get("expected_findings"), "Expected findings")
    for item in actual.values():
        if not isinstance(item.get("requirement_id"), str) or not isinstance(item.get("criterion"), str):
            raise EvaluationError("Report findings need requirement_id and criterion fields.")
    for item in expected.values():
        if not all(
            isinstance(item.get(key), str) and item[key].strip()
            for key in ("requirement_id", "criterion")
        ):
            raise EvaluationError("Expected findings need requirement_id and criterion fields.")

    matches = labels.get("matched")
    false_positives = labels.get("false_positive_finding_ids")
    missed = labels.get("missed_expected_ids")
    if not isinstance(matches, list) or not isinstance(false_positives, list) or not isinstance(missed, list):
        raise EvaluationError("Labels must include matched, false_positive_finding_ids, and missed_expected_ids arrays.")

    matched_actual = set()
    matched_expected = set()
    for match in matches:
        if not isinstance(match, dict):
            raise EvaluationError("Each match must be an object.")
        finding_id, expected_id = match.get("finding_id"), match.get("expected_id")
        if not isinstance(finding_id, str) or not isinstance(expected_id, str):
            raise EvaluationError("Each match needs string finding_id and expected_id values.")
        if finding_id not in actual or expected_id not in expected:
            raise EvaluationError("A match references an unknown finding or expected finding.")
        if (actual[finding_id].get("requirement_id"), actual[finding_id].get("criterion")) != (
            expected[expected_id]["requirement_id"], expected[expected_id]["criterion"]
        ):
            raise EvaluationError("A match must refer to the same requirement and criterion.")
        if finding_id in matched_actual or expected_id in matched_expected:
            raise EvaluationError("Finding matches must be one-to-one.")
        matched_actual.add(finding_id)
        matched_expected.add(expected_id)

    if any(not isinstance(value, str) for value in false_positives + missed):
        raise EvaluationError("Finding IDs in adjudication arrays must be strings.")
    if len(set(false_positives)) != len(false_positives) or len(set(missed)) != len(missed):
        raise EvaluationError("Adjudication arrays must not contain duplicate IDs.")
    false_positive_set, missed_set = set(false_positives), set(missed)
    if false_positive_set & matched_actual or missed_set & matched_expected:
        raise EvaluationError("A finding cannot be both matched and unmatched.")
    if matched_actual | false_positive_set != set(actual):
        raise EvaluationError("Every report finding must be matched or labeled as a false positive.")
    if matched_expected | missed_set != set(expected):
        raise EvaluationError("Every expected finding must be matched or labeled as missed.")

    true_positive_count = len(matches)
    false_positive_count = len(false_positive_set)
    false_negative_count = len(missed_set)
    predicted_count = true_positive_count + false_positive_count
    expected_count = true_positive_count + false_negative_count
    precision = true_positive_count / predicted_count if predicted_count else (0.0 if expected_count else None)
    recall = true_positive_count / expected_count if expected_count else (0.0 if predicted_count else None)
    f1 = None
    if precision is not None and recall is not None:
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0

    coverage_labels = labels.get("expected_coverage", [])
    if not isinstance(coverage_labels, list):
        raise EvaluationError("expected_coverage must be an array.")
    coverage_actual = {}
    report_coverage = report.get("coverage", [])
    if not isinstance(report_coverage, list):
        raise EvaluationError("Report coverage must be an array.")
    for item in report_coverage:
        if not isinstance(item, dict):
            raise EvaluationError("Report coverage entries must be objects.")
        key = (item.get("requirement_id"), item.get("criterion"))
        if not all(isinstance(value, str) for value in key):
            raise EvaluationError("Report coverage entries need string requirement_id and criterion fields.")
        if key in coverage_actual:
            raise EvaluationError("Report coverage contains duplicate requirement/criterion pairs.")
        coverage_actual[key] = item.get("result")
    coverage_correct = 0
    coverage_mismatches = []
    seen_coverage = set()
    for item in coverage_labels:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(key), str) for key in ("requirement_id", "criterion", "result")
        ):
            raise EvaluationError("Expected coverage entries need requirement_id, criterion, and result.")
        if item["result"] not in ("Pass", "Fail", "Unknown", "N/A"):
            raise EvaluationError("Expected coverage result must be Pass, Fail, Unknown, or N/A.")
        key = (item["requirement_id"], item["criterion"])
        if key in seen_coverage:
            raise EvaluationError("Expected coverage contains duplicate requirement/criterion pairs.")
        seen_coverage.add(key)
        actual_result = coverage_actual.get(key)
        if actual_result == item["result"]:
            coverage_correct += 1
        else:
            coverage_mismatches.append({
                "requirement_id": key[0],
                "criterion": key[1],
                "expected": item["result"],
                "actual": actual_result,
            })

    coverage_count = len(coverage_labels)
    return {
        "true_positives": true_positive_count,
        "false_positives": false_positive_count,
        "false_negatives": false_negative_count,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "coverage_expected": coverage_count,
        "coverage_correct": coverage_correct,
        "coverage_accuracy": coverage_correct / coverage_count if coverage_count else None,
        "coverage_mismatches": coverage_mismatches,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, help="review JSON generated by the pilot")
    parser.add_argument("--labels", help="human-adjudicated evaluation labels JSON")
    parser.add_argument("--fingerprint", action="store_true",
                        help="print the report fingerprint to put in the labels file, then exit")
    args = parser.parse_args(argv)
    if not args.fingerprint and not args.labels:
        parser.error("--labels is required unless --fingerprint is used")
    try:
        with open(args.report, encoding="utf-8") as file:
            report = json.load(file)
        if args.fingerprint:
            print(report_fingerprint(report))
            return 0
        with open(args.labels, encoding="utf-8") as file:
            labels = json.load(file)
        result = score_evaluation(report, labels)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, EvaluationError) as exc:
        print("Evaluation failed: {}".format(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
