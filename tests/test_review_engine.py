import json
import socket
import unittest
import urllib.error
from unittest.mock import patch

from review_engine import CRITERIA, ReviewError, check_ollama, compare_requirements, extract_requirements, ollama_request, render_markdown, review, validate_batch, validate_ollama_url


class ReviewEngineTests(unittest.TestCase):
    def setUp(self):
        self.payload = {
            "ollama_url": "http://127.0.0.1:11434",
            "model": "qwen3.5:latest",
            "local_confirmed": True,
            "requirements": {"name": "requirements.md", "text": "# Requirements\n| ID | Status | Requirement |\n| --- | --- | --- |\n| FR-A01 | Current | The system validates input. |\n| FR-A02 | Open | Define errors. |\n"},
            "guidelines": {"name": "guide.md", "text": "# Guide\nCheck clarity.\n"},
            "evidence": [],
            "ids": "FR-A01",
        }
        self.response = {
            "coverage": [{"requirement_id": "FR-A01", "criterion": criterion, "result": "Unknown", "reason": "Criteria not specified."} for criterion in CRITERIA],
            "findings": [{
                "requirement_id": "FR-A01", "severity": "Medium", "confidence": "High",
                "criterion": "Verifiable", "issue": "Validation criteria are missing.",
                "consequence": "The result cannot be verified.",
                "recommendation": "Ask the owner to define criteria.",
                "evidence": [{"source": "requirements.md", "line_start": 4, "line_end": 4}],
            }],
        }

    def test_extract_and_duplicate(self):
        self.assertEqual(["FR-A01", "FR-A02"], [x["id"] for x in extract_requirements(self.payload["requirements"]["text"])])
        with self.assertRaisesRegex(ReviewError, "Duplicate"):
            extract_requirements("| FR-A01 | x |\n| FR-A01 | y |")
        with self.assertRaisesRegex(ReviewError, "No requirement"):
            extract_requirements("# No identifiers")

    def test_compare_revisions_by_id_and_row_text(self):
        previous = "| FR-A01 | Current | Validates input. |\n| FR-A02 | Open | Define errors. |\n| FR-A03 | Open | Removed later. |\n"
        current = "# Moved down\n\n| fr-a01 |  Current | Validates   input. |\n| FR-A02 | Open | Define error codes. |\n| FR-A04 | Open | New. |\n"
        self.assertEqual(
            {"added": ["FR-A04"], "changed": ["FR-A02"], "unchanged": ["fr-a01"], "removed": ["FR-A03"]},
            compare_requirements(previous, current))
        with self.assertRaisesRegex(ReviewError, "Previous revision: No requirement"):
            compare_requirements("# none", current)

    def test_local_addresses_only(self):
        self.assertEqual("http://127.0.0.1:11434", validate_ollama_url(self.payload["ollama_url"]))
        for value in ["https://example.com", "http://example.com", "http://8.8.8.8", "http://127.0.0.1/x", "http://127.0.0.1@8.8.8.8"]:
            with self.subTest(value=value), self.assertRaises(ReviewError):
                validate_ollama_url(value)

    def test_invalid_citation_and_missing_coverage(self):
        entries = [{"id": "FR-A01"}]
        self.response["findings"][0]["evidence"][0]["line_end"] = 9
        with self.assertRaisesRegex(ReviewError, "invalid line"):
            validate_batch(self.response, entries, {"requirements.md": 4})
        with self.assertRaisesRegex(ReviewError, "omitted coverage"):
            validate_batch({"coverage": [], "findings": []}, entries, {})
        self.response["findings"][0]["evidence"][0]["line_end"] = 4
        with self.assertRaisesRegex(ReviewError, "not supplied"):
            validate_batch(self.response, [{"id": "FR-A01", "line": 3}], {"requirements.md": 4}, {"requirements.md": {3}})

    def test_review_and_markdown(self):
        replies = [{"version": "test"}, {}, {"message": {"content": json.dumps(self.response)}}]
        with patch("review_engine.ollama_request", side_effect=replies) as request:
            result = review(self.payload)
        self.assertEqual("test", result["ollama_version"])
        self.assertEqual(1, result["review_engine_version"])
        self.assertEqual(3, request.call_count)
        self.assertEqual(["FR-A01"], [item["id"] for item in result["scope"]])
        self.assertEqual("open", result["findings"][0]["status"])
        markdown = render_markdown(result)
        self.assertIn("Review engine version: 1", markdown)
        self.assertIn("Ollama version: test", markdown)
        self.assertIn("1 of 2 identified", markdown)
        self.assertIn("Unreviewed identified IDs: FR-A02", markdown)
        self.assertIn("requirements.md:4-4", markdown)
        self.assertIn("Singularity", markdown)
        self.assertIn("Insufficient evidence", markdown)
        self.assertNotIn("FR-A02 |", markdown)
        result["schema_version"] = 1
        result["coverage"] = [{"requirement_id": "FR-A01", "result": "Unknown", "reason": "Legacy result"}]
        self.assertIn("Overall (legacy)", render_markdown(result))

    def test_empty_selection_fails(self):
        self.payload["ids"] = []
        with self.assertRaisesRegex(ReviewError, "Select at least one"):
            review(self.payload)

    def test_invalid_output_is_retried_with_feedback(self):
        incomplete = {"coverage": [], "findings": []}
        replies = [{"version": "test"}, {}, {"message": {"content": json.dumps(incomplete)}},
                   {"message": {"content": json.dumps(self.response)}}]
        with patch("review_engine.ollama_request", side_effect=replies) as request:
            result = review(self.payload)
        self.assertEqual(len(CRITERIA), len(result["coverage"]))
        self.assertIn("omitted coverage", request.call_args.args[2]["messages"][1]["content"])

    def test_reject_remote_model_before_sending_documents(self):
        with patch("review_engine.ollama_request", side_effect=[{"version": "test"}, {"remote_host": "example.com"}]) as request:
            with self.assertRaisesRegex(ReviewError, "remote model"):
                review(self.payload)
        self.assertEqual(2, request.call_count)

    def test_check_ollama_success_and_bad_version(self):
        with patch("review_engine.ollama_request", side_effect=[{"version": "0.40.18"}, {}]) as request:
            result = check_ollama(self.payload["ollama_url"], self.payload["model"])
        self.assertEqual({"version": "0.40.18", "model": "qwen3.5:latest"}, result)
        self.assertEqual([("/api/version", None), ("/api/show", {"model": "qwen3.5:latest"})],
                         [(call.args[1], call.args[2]) for call in request.call_args_list])
        with patch("review_engine.ollama_request", return_value={}):
            with self.assertRaisesRegex(ReviewError, "invalid version"):
                check_ollama(self.payload["ollama_url"], self.payload["model"])

    def test_timeout_identifies_request_stage(self):
        for error in (urllib.error.URLError(socket.timeout("timed out")), socket.timeout("timed out")):
            with self.subTest(error=type(error).__name__), patch("review_engine.urllib.request.build_opener") as build:
                build.return_value.open.side_effect = error
                with self.assertRaisesRegex(ReviewError, r"/api/version timed out after 5 seconds"):
                    ollama_request(self.payload["ollama_url"], "/api/version", None, timeout=5)

    def test_preflight_failure_stops_review(self):
        with patch("review_engine.ollama_request", side_effect=ReviewError("connection timed out")) as request:
            with self.assertRaisesRegex(ReviewError, "connection timed out"):
                review(self.payload)
        request.assert_called_once_with(self.payload["ollama_url"], "/api/version", None, timeout=5)

    def test_explicit_confirmation_and_invalid_selection(self):
        self.payload["local_confirmed"] = False
        with self.assertRaisesRegex(ReviewError, "Confirm"):
            review(self.payload)
        self.payload["local_confirmed"] = True
        self.payload["ids"] = "FR-DOES-NOT-EXIST"
        with self.assertRaisesRegex(ReviewError, "Unknown requirement"):
            review(self.payload)


if __name__ == "__main__":
    unittest.main()
