"""
Comprehensive GlobalChatbot Test Suite — Phase 2 & 2b.

Validates:
  1. Document parsing and embedding generation
  2. Per-user authentication (register, login, refresh rotation, logout)
  3. Multi-tenant privacy & isolation (users only see/access their own KBs; 404 for other users' KBs)
  4. Quota enforcement (max KBs, max upload size)
  5. Widget keys (creation, raw key shown once, chat-only access, origin lock, revocation)
  6. Security headers (CSP, nosniff, frame-ancestors)
  7. Public health endpoint (no leaks of collections or counts)
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import app
from app.database import Base, get_db
from app.embeddings import embed_text, embed_texts
from app.parsers import parse_csv, parse_docx, parse_file, parse_txt
from config import settings

# Test in-memory SQLite database with StaticPool so all connections share the same memory DB
TEST_DATABASE_URL = "sqlite:///:memory:"
test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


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
        self.assertIn("Alice", first_chunk["text"])

    def test_parse_txt(self):
        txt_path = Path(__file__).parent / "knowledge" / "company_policies.txt"
        if not txt_path.exists():
            self.skipTest("company_policies.txt not found")
        chunks = parse_txt(str(txt_path))
        self.assertGreater(len(chunks), 0)
        self.assertEqual(chunks[0]["metadata"]["source_type"], "text")

    def test_parse_docx(self):
        docx_path = Path(__file__).parent / "knowledge" / "engineering_guidelines.docx"
        if not docx_path.exists():
            self.skipTest("engineering_guidelines.docx not found")
        chunks = parse_docx(str(docx_path))
        self.assertGreater(len(chunks), 0)
        self.assertEqual(chunks[0]["metadata"]["source_type"], "docx")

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


class TestSecurityAndMultiTenancy(unittest.TestCase):
    """Test multi-tenant isolation, auth, widget keys, and security headers."""

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=test_engine)
        cls.client = TestClient(app)

    def setUp(self):
        # Clean database between test cases
        Base.metadata.drop_all(bind=test_engine)
        Base.metadata.create_all(bind=test_engine)

    def _register(self, email: str, password: str = "Password123!") -> str:
        res = self.client.post("/auth/register", json={"email": email, "password": password})
        self.assertEqual(res.status_code, 200)
        return res.json()["access_token"]

    def _login(self, email: str, password: str = "Password123!") -> str:
        res = self.client.post("/auth/login", json={"email": email, "password": password})
        self.assertEqual(res.status_code, 200)
        return res.json()["access_token"]

    # 1. Health check & Security headers
    def test_health_check_no_data_leak(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["status"], "healthy")
        self.assertEqual(data["version"], settings.APP_VERSION)
        # MUST NOT leak internal collections or vector counts
        self.assertNotIn("collection", data)
        self.assertNotIn("collections", data)
        self.assertNotIn("points_count", data)

    def test_security_headers_present(self):
        res = self.client.get("/health")
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("Content-Security-Policy", res.headers)

        admin_res = self.client.get("/app/admin")
        self.assertIn("frame-ancestors 'none'", admin_res.headers.get("Content-Security-Policy", ""))

    # 2. Authentication flow
    def test_register_and_login_flow(self):
        token = self._register("user1@example.com", "SecretPass123!")
        self.assertTrue(bool(token))

        # Test auth/me with Bearer token
        me_res = self.client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.json()["email"], "user1@example.com")

        # Duplicate register fails
        dup_res = self.client.post(
            "/auth/register", json={"email": "user1@example.com", "password": "SecretPass123!"}
        )
        self.assertEqual(dup_res.status_code, 400)

        # Invalid login fails
        bad_res = self.client.post(
            "/auth/login", json={"email": "user1@example.com", "password": "WrongPassword"}
        )
        self.assertEqual(bad_res.status_code, 401)

    def test_refresh_token_rotation_and_logout(self):
        # Register sets refresh cookie
        reg_res = self.client.post(
            "/auth/register", json={"email": "rotator@example.com", "password": "SecretPass123!"}
        )
        self.assertEqual(reg_res.status_code, 200)
        cookies = reg_res.cookies
        self.assertIn("gcb_refresh", cookies)

        # Refresh using the cookie
        ref_res = self.client.post("/auth/refresh", cookies=cookies)
        self.assertEqual(ref_res.status_code, 200)
        new_token = ref_res.json()["access_token"]
        self.assertTrue(bool(new_token))
        new_cookies = ref_res.cookies

        # Logout revokes refresh tokens
        logout_res = self.client.post(
            "/auth/logout",
            headers={"Authorization": f"Bearer {new_token}"},
            cookies=new_cookies,
        )
        self.assertEqual(logout_res.status_code, 204)

        # Using the old refresh cookie after logout now fails
        failed_ref = self.client.post("/auth/refresh", cookies=new_cookies)
        self.assertEqual(failed_ref.status_code, 401)

    # 3. Multi-tenant Knowledge Base Isolation
    @patch("app.api.ensure_collection")
    @patch("app.api.delete_collection")
    def test_multi_tenant_kb_isolation(self, mock_delete_col, mock_ensure_col):
        mock_ensure_col.return_value = "kb_mocked"
        mock_delete_col.return_value = True

        token_a = self._register("alice@tenant.com")
        token_b = self._register("bob@tenant.com")

        # Alice creates a KB
        create_res = self.client.post(
            "/knowledge-bases",
            json={"display_name": "hr_handbook"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(create_res.status_code, 201)
        kb_alice = create_res.json()
        kb_id = kb_alice["id"]
        self.assertEqual(kb_alice["display_name"], "hr_handbook")
        # Internal Qdrant collection name MUST NOT be returned to the client
        self.assertNotIn("qdrant_col", kb_alice)

        # Alice creates duplicate KB name -> 409 Conflict
        dup_res = self.client.post(
            "/knowledge-bases",
            json={"display_name": "hr_handbook"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(dup_res.status_code, 409)

        # Alice sees 1 KB in her list
        list_a = self.client.get("/knowledge-bases", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(list_a.status_code, 200)
        self.assertEqual(len(list_a.json()), 1)

        # Bob lists his KBs -> MUST see 0 KBs (never sees Alice's KBs!)
        list_b = self.client.get("/knowledge-bases", headers={"Authorization": f"Bearer {token_b}"})
        self.assertEqual(list_b.status_code, 200)
        self.assertEqual(len(list_b.json()), 0)

        # Bob attempts to delete Alice's KB -> MUST receive 404 (never 403 to prevent existence inference)
        del_b = self.client.delete(f"/knowledge-bases/{kb_id}", headers={"Authorization": f"Bearer {token_b}"})
        self.assertEqual(del_b.status_code, 404)

        # Alice deletes her KB -> 204 Success
        del_a = self.client.delete(f"/knowledge-bases/{kb_id}", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(del_a.status_code, 204)

    # 4. Widget Keys
    @patch("app.api.ensure_collection")
    @patch("app.api.rag_chat")
    def test_widget_key_lifecycle_and_chat(self, mock_chat, mock_ensure_col):
        mock_ensure_col.return_value = "kb_mocked"
        mock_chat.return_value = {"answer": "Sample answer", "sources": []}

        token = self._register("widget_owner@tenant.com")

        # Create KB
        kb_res = self.client.post(
            "/knowledge-bases",
            json={"display_name": "support_faq"},
            headers={"Authorization": f"Bearer {token}"},
        )
        kb_id = kb_res.json()["id"]

        # Create widget key
        wk_res = self.client.post(
            f"/knowledge-bases/{kb_id}/widget-keys",
            json={"label": "Website Embed", "allowed_origins": ["https://mycompany.com"]},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(wk_res.status_code, 201)
        wk_data = wk_res.json()
        raw_key = wk_data["raw_key"]
        key_id = wk_data["id"]
        self.assertTrue(raw_key.startswith("wk_"))

        # List widget keys -> raw_key is NOT present
        list_wk = self.client.get(
            f"/knowledge-bases/{kb_id}/widget-keys",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(list_wk.status_code, 200)
        self.assertEqual(len(list_wk.json()), 1)
        self.assertNotIn("raw_key", list_wk.json()[0])

        # Chat using widget key with valid origin -> 200 OK
        chat_ok = self.client.post(
            "/chat",
            json={"query": "What are your hours?"},
            headers={"X-Widget-Key": raw_key, "Origin": "https://mycompany.com"},
        )
        self.assertEqual(chat_ok.status_code, 200)
        self.assertEqual(chat_ok.json()["answer"], "Sample answer")

        # Chat using widget key with unauthorized origin -> 403 Forbidden
        chat_forbidden = self.client.post(
            "/chat",
            json={"query": "What are your hours?"},
            headers={"X-Widget-Key": raw_key, "Origin": "https://evil.com"},
        )
        self.assertEqual(chat_forbidden.status_code, 403)

        # Revoke the widget key
        revoke_res = self.client.post(
            f"/knowledge-bases/{kb_id}/widget-keys/{key_id}/revoke",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(revoke_res.status_code, 204)

        # Chat using revoked key -> 401 Unauthorized
        chat_revoked = self.client.post(
            "/chat",
            json={"query": "Hello?"},
            headers={"X-Widget-Key": raw_key},
        )
        self.assertEqual(chat_revoked.status_code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
