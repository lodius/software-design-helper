import http.client
import json
import threading
import tempfile
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from app import Handler, TOKEN
from review_engine import ReviewError


class ConnectionEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def post(self, payload, token=TOKEN, path="/api/check-ollama"):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request("POST", path, json.dumps(payload), {
                "Host": "127.0.0.1:8765",
                "Content-Type": "application/json",
                "X-Review-Token": token,
            })
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_check_and_error(self):
        payload = {"ollama_url": "http://127.0.0.1:11434", "model": "qwen3.5:latest"}
        with patch("app.check_ollama", return_value={"version": "0.40.18", "model": "qwen3.5:latest"}) as check:
            status, result = self.post(payload)
        self.assertEqual(200, status)
        self.assertEqual("0.40.18", result["version"])
        check.assert_called_once_with(payload["ollama_url"], payload["model"])
        with patch("app.check_ollama", side_effect=ReviewError("model not found")):
            status, result = self.post(payload)
        self.assertEqual(400, status)
        self.assertIn("model not found", result["error"])
        self.assertEqual(403, self.post(payload, token="invalid")[0])

    def test_requirements_detection(self):
        status, result = self.post({"name": "sample.md", "text": "| FR-A01 | current |\n| FR-A02 | open |"}, path="/api/requirements")
        self.assertEqual(200, status)
        self.assertEqual(["FR-A01", "FR-A02"], [row["id"] for row in result["requirements"]])
        self.assertEqual(400, self.post({"name": "empty.md", "text": "No rows"}, path="/api/requirements")[0])

    def test_requirements_comparison_endpoint(self):
        payload = {"previous": {"name": "old.md", "text": "| FR-A01 | a |\n| FR-A02 | b |"},
                   "current": {"name": "new.md", "text": "| FR-A01 | a |\n| FR-A02 | c |"}}
        status, result = self.post(payload, path="/api/requirements/compare")
        self.assertEqual((200, ["FR-A02"], ["FR-A01"]), (status, result["changed"], result["unchanged"]))
        payload["previous"]["text"] = "No rows"
        self.assertEqual(400, self.post(payload, path="/api/requirements/compare")[0])

    def test_saved_review_endpoints(self):
        report = {
            "schema_version": 2,
            "created_at": "2026-12-18T00:00:00+00:00",
            "model": "local-test-model",
            "options": {},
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
        with tempfile.TemporaryDirectory() as directory, patch(
            "knowledge.DATABASE", Path(directory) / "local" / "reviews.sqlite3"
        ):
            status, saved = self.post({"report": report}, path="/api/review-history/save")
            self.assertEqual(200, status)
            status, loaded = self.post({"id": saved["id"]}, path="/api/review-history/load")
            self.assertEqual((200, report), (status, loaded["report"]))
            status, listing = self.post({}, path="/api/review-history/list")
            self.assertEqual(200, status)
            self.assertEqual(saved["id"], listing["reviews"][0]["id"])
            status, deleted = self.post({"id": saved["id"]}, path="/api/review-history/delete")
            self.assertEqual((200, {"deleted": True}), (status, deleted))
            self.assertEqual(400, self.post({"id": saved["id"]}, path="/api/review-history/load")[0])


if __name__ == "__main__":
    unittest.main()
