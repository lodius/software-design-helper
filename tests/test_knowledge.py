import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from knowledge import add_documents, list_documents, load_documents, retrieve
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


if __name__ == "__main__":
    unittest.main()
