import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from review_history import delete_review, list_reviews, load_review, save_review
from review_engine import ReviewError


class ReviewHistoryTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database = Path(self.directory.name) / "local" / "reviews.sqlite3"
        self.database_patch = patch("knowledge.DATABASE", self.database)
        self.database_patch.start()
        self.addCleanup(self.database_patch.stop)
        self.addCleanup(self.directory.cleanup)
        self.report = {
            "schema_version": 2,
            "created_at": "2026-12-18T00:00:00+00:00",
            "model": "local-test-model",
            "options": {"temperature": 0.1},
            "documents": [{"name": "requirements.md", "sha256": "abc123"}],
            "scope": [{"id": "FR-A01", "line": 2}],
            "total_identified": 1,
            "unreviewed_ids": [],
            "coverage": [{
                "requirement_id": "FR-A01", "criterion": "Clarity",
                "result": "Unknown", "reason": "Needs review.",
            }],
            "findings": [],
        }

    def test_save_load_list_and_delete(self):
        saved = save_review(self.report)
        self.assertEqual(self.report, load_review(saved["id"]))
        listing = list_reviews()
        self.assertEqual(1, len(listing))
        self.assertEqual("local-test-model", listing[0]["model"])
        self.assertEqual(1, listing[0]["scope_count"])
        delete_review(saved["id"])
        self.assertEqual([], list_reviews())
        with self.assertRaisesRegex(ReviewError, "not found"):
            load_review(saved["id"])

    def test_invalid_report_is_not_saved(self):
        with self.assertRaisesRegex(ReviewError, "Unsupported review JSON"):
            save_review({"schema_version": 99})
        self.assertEqual([], list_reviews())

    def test_set_level_findings_are_validated_and_round_trip(self):
        self.report["set_analysis"] = True
        self.report["set_findings"] = [{
            "id": "SET-001", "category": "Gap", "requirement_ids": ["FR-A01"], "severity": "Low",
            "confidence": "Low", "issue": "i", "consequence": "c", "recommendation": "r", "status": "open",
            "evidence": [{"source": "requirements.md", "line_start": 2, "line_end": 2}],
        }]
        saved = save_review(self.report)
        self.assertEqual(self.report, load_review(saved["id"]))
        self.report["set_findings"][0]["status"] = "bogus"
        with self.assertRaisesRegex(ReviewError, "invalid set-level finding"):
            save_review(self.report)


if __name__ == "__main__":
    unittest.main()
