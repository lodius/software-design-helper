import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from knowledge import add_documents, delete_documents, list_documents, load_documents, retrieve
from review_engine import ReviewError


class KnowledgeTests(unittest.TestCase):
    def test_versions_scope_and_retrieval(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("knowledge.DATABASE", Path(directory) / "store" / "knowledge.sqlite3"):
                first = add_documents("camera", [{"name": "plug.md", "text": "Plug control uses readback.\nLighting device state."}])
                self.assertEqual(1, len(first))
                again = add_documents("camera", [{"name": "plug.md", "text": "Plug control uses readback.\nLighting device state."}])
                self.assertEqual(1, len(again))
                versions = add_documents("camera", [{"name": "plug.md", "text": "Plug control uses readback after command."}])
                self.assertEqual(2, len(versions))
                self.assertEqual([], list_documents("other"))
                with self.assertRaisesRegex(ReviewError, "another project"):
                    load_documents("other", [versions[0]["id"]])
                selected = load_documents("camera", [first[0]["id"]])
                excerpts = retrieve(selected, [{"text": "The plug readback verifies lighting."}])
                self.assertEqual(1, len(excerpts))
                self.assertEqual((1, 2), (excerpts[0]["line_start"], excerpts[0]["line_end"]))
                self.assertIn(first[0]["sha256"], excerpts[0]["source"])
                self.assertEqual([], retrieve(selected, [{"text": "unrelated quantum"}]))

    def test_version_numbers_current_flag_and_delete(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("knowledge.DATABASE", Path(directory) / "store" / "knowledge.sqlite3"):
                add_documents("camera", [{"name": "a.md", "text": "one"}, {"name": "b.md", "text": "bee"}])
                docs = add_documents("camera", [{"name": "a.md", "text": "two"}])
                add_documents("other", [{"name": "a.md", "text": "one"}])
                summary = {(d["name"], d["version"]): d["current"] for d in docs}
                self.assertEqual({("a.md", 1): False, ("a.md", 2): True, ("b.md", 1): True}, summary)
                old = [d["id"] for d in docs if not d["current"]]
                remaining = delete_documents("camera", old)
                self.assertEqual({("a.md", 1), ("b.md", 1)}, {(d["name"], d["version"]) for d in remaining})
                self.assertTrue(all(d["current"] for d in remaining))
                other_id = list_documents("other")[0]["id"]
                with self.assertRaisesRegex(ReviewError, "another project"):
                    delete_documents("camera", [other_id])
                with self.assertRaisesRegex(ReviewError, "distinct"):
                    delete_documents("camera", [])
                self.assertEqual(1, len(list_documents("other")))


if __name__ == "__main__":
    unittest.main()
