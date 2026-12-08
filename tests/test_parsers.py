"""Document parsing unit tests."""

import unittest

from app.rag.parsers import parse_csv, parse_docx, parse_file, parse_txt
from tests.conftest import PROJECT_ROOT


class TestDocumentParsers(unittest.TestCase):
    """Test parsing across multiple file formats."""

    def test_parse_csv(self):
        csv_path = PROJECT_ROOT / "knowledge" / "employees.csv"
        if not csv_path.exists():
            self.skipTest("employees.csv not found")
        chunks = parse_csv(str(csv_path), chunk_size=3)
        self.assertGreater(len(chunks), 0)
        first_chunk = chunks[0]
        self.assertIn("text", first_chunk)
        self.assertIn("metadata", first_chunk)
        self.assertEqual(first_chunk["metadata"]["source_type"], "csv")
        self.assertIn("Alice", first_chunk["text"])

    def test_parse_txt(self):
        txt_path = PROJECT_ROOT / "knowledge" / "company_policies.txt"
        if not txt_path.exists():
            self.skipTest("company_policies.txt not found")
        chunks = parse_txt(str(txt_path))
        self.assertGreater(len(chunks), 0)
        self.assertEqual(chunks[0]["metadata"]["source_type"], "text")

    def test_parse_docx(self):
        docx_path = PROJECT_ROOT / "knowledge" / "engineering_guidelines.docx"
        if not docx_path.exists():
            self.skipTest("engineering_guidelines.docx not found")
        chunks = parse_docx(str(docx_path))
        self.assertGreater(len(chunks), 0)
        self.assertEqual(chunks[0]["metadata"]["source_type"], "docx")

    def test_unsupported_file_format(self):
        with self.assertRaises(ValueError):
            parse_file("invalid_file.xyz")


if __name__ == "__main__":
    unittest.main(verbosity=2)
