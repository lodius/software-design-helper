import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from evaluate import EvaluationError, main, report_fingerprint, score_evaluation


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.report = {
            "findings": [
                {"id": "REV-001", "requirement_id": "FR-A01", "criterion": "Clarity"},
                {"id": "REV-002", "requirement_id": "FR-A01", "criterion": "Clarity"},
            ],
            "coverage": [
                {"requirement_id": "FR-A01", "criterion": "Clarity", "result": "Fail"},
                {"requirement_id": "FR-A01", "criterion": "Verifiability", "result": "Pass"},
            ],
        }
        self.labels = {
            "schema_version": 1,
            "report_fingerprint": report_fingerprint(self.report),
            "expected_findings": [
                {"id": "F-1", "requirement_id": "FR-A01", "criterion": "Clarity"},
                {"id": "F-2", "requirement_id": "FR-A01", "criterion": "Clarity"},
            ],
            "expected_coverage": [
                {"requirement_id": "FR-A01", "criterion": "Clarity", "result": "Fail"},
                {"requirement_id": "FR-A01", "criterion": "Verifiability", "result": "Fail"},
            ],
            "matched": [{"finding_id": "REV-001", "expected_id": "F-1"}],
            "false_positive_finding_ids": ["REV-002"],
            "missed_expected_ids": ["F-2"],
        }

    def test_precision_recall_and_coverage(self):
        result = score_evaluation(self.report, self.labels)
        self.assertEqual((1, 1, 1), (
            result["true_positives"], result["false_positives"], result["false_negatives"]
        ))
        self.assertEqual((0.5, 0.5, 0.5), (result["precision"], result["recall"], result["f1"]))
        self.assertEqual(0.5, result["coverage_accuracy"])
        self.assertEqual("Verifiability", result["coverage_mismatches"][0]["criterion"])

    def test_requires_complete_one_to_one_adjudication(self):
        self.labels["false_positive_finding_ids"] = []
        with self.assertRaisesRegex(EvaluationError, "Every report finding"):
            score_evaluation(self.report, self.labels)

    def test_rejects_match_for_different_requirement_or_criterion(self):
        self.labels["expected_findings"][0]["criterion"] = "Consistency"
        with self.assertRaisesRegex(EvaluationError, "same requirement and criterion"):
            score_evaluation(self.report, self.labels)

    def test_no_generated_findings_scores_zero_recall_and_f1(self):
        self.report["findings"] = []
        self.labels["report_fingerprint"] = report_fingerprint(self.report)
        self.labels["matched"] = []
        self.labels["false_positive_finding_ids"] = []
        self.labels["missed_expected_ids"] = ["F-1", "F-2"]
        result = score_evaluation(self.report, self.labels)
        self.assertEqual((0.0, 0.0, 0.0), (result["precision"], result["recall"], result["f1"]))

    def test_labels_for_a_different_report_are_rejected(self):
        other = json.loads(json.dumps(self.report))
        other["created_at"] = "2026-12-19T00:00:00+00:00"
        with self.assertRaisesRegex(EvaluationError, "different report"):
            score_evaluation(other, self.labels)
        other = json.loads(json.dumps(self.report))
        other["findings"][0]["issue"] = "Changed content under the same ID"
        with self.assertRaisesRegex(EvaluationError, "different report"):
            score_evaluation(other, self.labels)

    def test_missing_fingerprint_is_rejected(self):
        del self.labels["report_fingerprint"]
        with self.assertRaisesRegex(EvaluationError, "report_fingerprint"):
            score_evaluation(self.report, self.labels)

    def test_disposition_edits_do_not_change_fingerprint(self):
        self.report["set_findings"] = [{"id": "SET-001", "status": "open", "category": "Gap"}]
        before = report_fingerprint(self.report)
        for finding in self.report["findings"] + self.report["set_findings"]:
            finding["status"] = "accepted"
        self.assertEqual(before, report_fingerprint(self.report))
        self.report["set_findings"][0]["category"] = "Conflict"
        self.assertNotEqual(before, report_fingerprint(self.report))

    def test_cli_prints_fingerprint_and_rejects_mismatched_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            report_path, labels_path = Path(directory, "report.json"), Path(directory, "labels.json")
            report_path.write_text(json.dumps(self.report), encoding="utf-8")
            labels_path.write_text(json.dumps(self.labels), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(0, main(["--report", str(report_path), "--fingerprint"]))
            self.assertEqual(self.labels["report_fingerprint"], output.getvalue().strip())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, main(["--report", str(report_path), "--labels", str(labels_path)]))
            self.report["created_at"] = "2026-12-19T00:00:00+00:00"
            report_path.write_text(json.dumps(self.report), encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                self.assertEqual(2, main(["--report", str(report_path), "--labels", str(labels_path)]))
            self.assertIn("fingerprint mismatch", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
