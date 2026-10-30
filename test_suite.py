"""
GlobalChatbot Test Suite.
Validates document parsing, metadata structure, embedding generation,
API routing, authentication, and error handling.
"""

import sys
import unittest
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from app.parsers import parse_csv, parse_docx, parse_txt, parse_file
from app.embeddings import embed_text, embed_texts
from config import settings
from fastapi.testclient import TestClient
from app.api import app


class TestDocumentParsers(unittest.TestCase):
    """Test parsing across multiple file formats."""

    def test_parse_csv(self):
        csv_path = Path(__file__).parent / "knowledge" / "employees.csv"
        if not csv_path.exists():
            self.skipTest("employees.csv not found")
        chunks = parse_csv(str(csv_path), chunk_size=3)
        self.assertGreater(len(chunks), 0)
        first_chunk = chunks[0]
        self.assertIn("text", first_chunk)
        self.assertIn("metadata", first_chunk)
        self.assertEqual(first_chunk["metadata"]["source_type"], "csv")
        self.assertIn("rows", first_chunk["metadata"])
        self.assertIn("Alice", first_chunk["text"])

    def test_parse_txt(self):
        txt_path = Path(__file__).parent / "knowledge" / "company_policies.txt"
        if not txt_path.exists():
            self.skipTest("company_policies.txt not found")
        chunks = parse_txt(str(txt_path))
        self.assertGreater(len(chunks), 0)
        self.assertEqual(chunks[0]["metadata"]["source_type"], "text")
        self.assertIn("chunk_index", chunks[0]["metadata"])

    def test_parse_docx(self):
        docx_path = Path(__file__).parent / "knowledge" / "engineering_guidelines.docx"
        if not docx_path.exists():
            self.skipTest("engineering_guidelines.docx not found")
        chunks = parse_docx(str(docx_path))
        self.assertGreater(len(chunks), 0)
        self.assertEqual(chunks[0]["metadata"]["source_type"], "docx")
        self.assertIn("MacBook", chunks[0]["text"])

    def test_unsupported_file_format(self):
        with self.assertRaises(ValueError):
            parse_file("invalid_file.xyz")


class TestEmbeddings(unittest.TestCase):
    """Test embedding model loading and vector dimensions."""

    def test_embed_text_dimension(self):
        vec = embed_text("Test sentence for embedding")
        self.assertEqual(len(vec), settings.EMBEDDING_DIMENSION)

    def test_embed_texts_batch(self):
        sentences = ["Sentence 1", "Sentence 2", "Sentence 3"]
        vecs = embed_texts(sentences)
        self.assertEqual(len(vecs), 3)
        for v in vecs:
            self.assertEqual(len(v), settings.EMBEDDING_DIMENSION)


class TestApiEndpoints(unittest.TestCase):
    """Test REST API endpoints and authentication."""

    def setUp(self):
        self.client = TestClient(app)

    def test_health_check(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "healthy")
        self.assertIn("collection", data)

    def test_widget_js_served(self):
        res = self.client.get("/widget.js")
        self.assertEqual(res.status_code, 200)
        self.assertIn("application/javascript", res.headers.get("content-type", ""))
        self.assertIn("GlobalChatbot", res.text)

    def test_chat_page_served(self):
        res = self.client.get("/chat-page")
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/html", res.headers.get("content-type", ""))
        self.assertIn("GlobalChatbot", res.text)

    def test_chat_unauthenticated(self):
        res = self.client.post("/chat", json={"query": "Hello"})
        self.assertEqual(res.status_code, 401)

    def test_chat_authenticated_invalid_key(self):
        res = self.client.post(
            "/chat",
            json={"query": "Hello"},
            headers={"X-API-Key": "wrong-key"}
        )
        self.assertEqual(res.status_code, 401)

    def test_upload_unauthenticated(self):
        res = self.client.post(
            "/upload",
            files={"file": ("test.txt", b"sample content", "text/plain")}
        )
        self.assertEqual(res.status_code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)

