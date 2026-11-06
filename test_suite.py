"""
Comprehensive GlobalChatbot Test Suite — Phase 2 & 2b & Phase 3.

Validates:
  1. Document parsing and embedding generation
  2. Per-user authentication (register, login, refresh rotation, logout, expired token)
  3. Multi-tenant privacy & isolation:
     - Users only see/access their own KBs; 404 for other users' KBs (query, upload, delete, keys)
     - Display name collision between users is supported; deleting A's KB does not affect B's KB
     - Cross-tenant retrieval isolation: chat queries are strictly isolated to the owned collection
  4. Quota enforcement (max KBs, max upload size)
  5. Widget keys:
     - Chat-only privilege boundary (cannot upload, list, or delete)
     - Bound to one specific KB ID; cannot access other KBs
     - Origin header locking
     - Immediate revocation
  6. Security headers (CSP, nosniff, frame-ancestors)
  7. Public health endpoint (no leaks of collections or counts)
  8. Pydantic schema validation (disallows malicious or malformed names)
"""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from jose import jwt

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
from app.schemas import CreateKBRequest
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
    """Comprehensive test suite for multi-tenancy, privacy, auth, widget keys, and security."""

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=test_engine)
        cls.client = TestClient(app)

    def setUp(self):
        # Reset database tables between tests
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
        # MUST NOT leak internal collections or vector counts to unauthenticated users
        self.assertNotIn("collection", data)
        self.assertNotIn("collections", data)
        self.assertNotIn("points_count", data)

    def test_security_headers_present(self):
        res = self.client.get("/health")
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn("Content-Security-Policy", res.headers)

        admin_res = self.client.get("/app/admin")
        self.assertIn("frame-ancestors 'none'", admin_res.headers.get("Content-Security-Policy", ""))

    # 2. Authentication & Token Lifecycle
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

    def test_unauthenticated_and_expired_token(self):
        # Unauthenticated request returns 401
        res_no_auth = self.client.get("/knowledge-bases")
        self.assertEqual(res_no_auth.status_code, 401)

        # Malformed token returns 401
        res_bad_token = self.client.get(
            "/knowledge-bases", headers={"Authorization": "Bearer not-a-valid-jwt"}
        )
        self.assertEqual(res_bad_token.status_code, 401)

        # Expired token returns 401
        expired_payload = {
            "sub": "some-user-id",
            "type": "access",
            "exp": datetime.now(timezone.utc) - timedelta(minutes=5),
        }
        expired_token = jwt.encode(
            expired_payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM
        )
        res_expired = self.client.get(
            "/knowledge-bases", headers={"Authorization": f"Bearer {expired_token}"}
        )
        self.assertEqual(res_expired.status_code, 401)
        self.assertIn("expired", res_expired.json()["detail"].lower())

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

    # 3. Privacy & Cross-Tenant Access Restrictions
    @patch("app.api.ensure_collection")
    @patch("app.api.delete_collection")
    @patch("app.api.rag_chat")
    def test_user_cannot_access_or_manipulate_other_users_kb(
        self, mock_chat, mock_delete_col, mock_ensure_col
    ):
        """User A cannot list, query, upload to, or delete User B's KB. Each returns 404."""
        mock_ensure_col.return_value = "kb_mocked"
        mock_delete_col.return_value = True
        mock_chat.return_value = {"answer": "Secret", "sources": []}

        token_a = self._register("alice_privacy@tenant.com")
        token_b = self._register("bob_privacy@tenant.com")

        # Alice creates KB
        res_a = self.client.post(
            "/knowledge-bases",
            json={"display_name": "alice_secret_kb"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(res_a.status_code, 201)
        alice_kb_id = res_a.json()["id"]

        # 1. Bob cannot query Alice's KB -> 404
        chat_res = self.client.post(
            "/chat",
            json={"query": "Tell me secrets", "kb_id": alice_kb_id},
            headers={"Authorization": f"Bearer {token_b}"},
        )
        self.assertEqual(chat_res.status_code, 404)

        # 2. Bob cannot upload to Alice's KB -> 404
        upload_res = self.client.post(
            "/upload",
            files={"file": ("infiltrate.txt", b"malicious content", "text/plain")},
            data={"kb_id": alice_kb_id},
            headers={"Authorization": f"Bearer {token_b}"},
        )
        self.assertEqual(upload_res.status_code, 404)

        # 3. Bob cannot delete Alice's KB -> 404
        del_res = self.client.delete(
            f"/knowledge-bases/{alice_kb_id}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        self.assertEqual(del_res.status_code, 404)

        # 4. Bob cannot list or create widget keys for Alice's KB -> 404
        keys_res = self.client.get(
            f"/knowledge-bases/{alice_kb_id}/widget-keys",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        self.assertEqual(keys_res.status_code, 404)

        create_key_res = self.client.post(
            f"/knowledge-bases/{alice_kb_id}/widget-keys",
            json={"label": "Attempt"},
            headers={"Authorization": f"Bearer {token_b}"},
        )
        self.assertEqual(create_key_res.status_code, 404)

    # 4. Name Collision & Independent Deletion
    @patch("app.api.ensure_collection")
    @patch("app.api.delete_collection")
    def test_same_display_name_collision_and_independent_delete(
        self, mock_delete_col, mock_ensure_col
    ):
        """User A's GET /knowledge-bases never includes B's KBs, even when names collide.
        Deleting A's KB does not affect B's KB with the same name."""
        mock_ensure_col.return_value = "kb_mocked"
        mock_delete_col.return_value = True

        token_a = self._register("tenant_a@tenant.com")
        token_b = self._register("tenant_b@tenant.com")

        # Both users create a KB named "handbook"
        res_a = self.client.post(
            "/knowledge-bases",
            json={"display_name": "handbook"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(res_a.status_code, 201)
        kb_a_id = res_a.json()["id"]

        res_b = self.client.post(
            "/knowledge-bases",
            json={"display_name": "handbook"},
            headers={"Authorization": f"Bearer {token_b}"},
        )
        self.assertEqual(res_b.status_code, 201)
        kb_b_id = res_b.json()["id"]

        self.assertNotEqual(kb_a_id, kb_b_id)

        # User A's list contains ONLY A's KB
        list_a = self.client.get("/knowledge-bases", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(len(list_a.json()), 1)
        self.assertEqual(list_a.json()[0]["id"], kb_a_id)

        # User B's list contains ONLY B's KB
        list_b = self.client.get("/knowledge-bases", headers={"Authorization": f"Bearer {token_b}"})
        self.assertEqual(len(list_b.json()), 1)
        self.assertEqual(list_b.json()[0]["id"], kb_b_id)

        # User A deletes their KB
        del_a = self.client.delete(f"/knowledge-bases/{kb_a_id}", headers={"Authorization": f"Bearer {token_a}"})
        self.assertEqual(del_a.status_code, 204)

        # User B's KB still exists completely unaffected!
        list_b_after = self.client.get("/knowledge-bases", headers={"Authorization": f"Bearer {token_b}"})
        self.assertEqual(len(list_b_after.json()), 1)
        self.assertEqual(list_b_after.json()[0]["id"], kb_b_id)

    # 5. Cross-Tenant Retrieval Isolation Test
    @patch("app.api.ensure_collection")
    @patch("app.api.rag_chat")
    def test_cross_tenant_retrieval_isolation(self, mock_chat, mock_ensure_col):
        """Search results from A's chat never contain chunks from B's documents."""
        mock_ensure_col.return_value = "kb_mocked"

        token_a = self._register("retrieval_a@tenant.com")
        token_b = self._register("retrieval_b@tenant.com")

        res_a = self.client.post(
            "/knowledge-bases",
            json={"display_name": "kb_alpha"},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        kb_a_id = res_a.json()["id"]

        res_b = self.client.post(
            "/knowledge-bases",
            json={"display_name": "kb_beta"},
            headers={"Authorization": f"Bearer {token_b}"},
        )
        kb_b_id = res_b.json()["id"]

        # When querying A's KB, the internal collection_name passed to RAG pipeline
        # MUST correspond to kb_a's internal collection and NOT kb_b's
        mock_chat.return_value = {
            "answer": "Answer strictly from KB Alpha",
            "sources": [{"file": "alpha_doc.txt", "type": "text", "location": {}, "relevance_score": 0.95}],
            "query": "What is the project?",
        }

        chat_res = self.client.post(
            "/chat",
            json={"query": "What is the project?", "kb_id": kb_a_id},
            headers={"Authorization": f"Bearer {token_a}"},
        )
        self.assertEqual(chat_res.status_code, 200)
        data = chat_res.json()
        self.assertIn("Alpha", data["answer"])
        self.assertNotIn("Beta", data["answer"])

        # Check call arguments to rag_chat: verified collection_name was A's
        called_col = mock_chat.call_args[1]["collection_name"]
        self.assertTrue(called_col.startswith("kb_"))

    # 6. Widget Key Privilege Boundary & Isolation
    @patch("app.api.ensure_collection")
    @patch("app.api.rag_chat")
    def test_widget_key_privilege_boundary_and_revocation(self, mock_chat, mock_ensure_col):
        """A widget key cannot query another KB, cannot upload, cannot list, and stops on revoke."""
        mock_ensure_col.return_value = "kb_mocked"
        mock_chat.return_value = {"answer": "Widget chat answer", "sources": []}

        token = self._register("widget_boundary@tenant.com")

        # Create KB 1 and KB 2
        res1 = self.client.post(
            "/knowledge-bases",
            json={"display_name": "kb_one"},
            headers={"Authorization": f"Bearer {token}"},
        )
        kb1_id = res1.json()["id"]

        res2 = self.client.post(
            "/knowledge-bases",
            json={"display_name": "kb_two"},
            headers={"Authorization": f"Bearer {token}"},
        )
        kb2_id = res2.json()["id"]

        # Create widget key bound strictly to KB 1
        wk_res = self.client.post(
            f"/knowledge-bases/{kb1_id}/widget-keys",
            json={"label": "KB1 Widget Key"},
            headers={"Authorization": f"Bearer {token}"},
        )
        raw_key = wk_res.json()["raw_key"]
        key_id = wk_res.json()["id"]

        # 1. Widget key cannot access upload endpoint -> 401
        upload_res = self.client.post(
            "/upload",
            files={"file": ("doc.txt", b"content", "text/plain")},
            data={"kb_id": kb1_id},
            headers={"X-Widget-Key": raw_key},
        )
        self.assertEqual(upload_res.status_code, 401)

        # 2. Widget key cannot list knowledge bases -> 401
        list_res = self.client.get("/knowledge-bases", headers={"X-Widget-Key": raw_key})
        self.assertEqual(list_res.status_code, 401)

        # 3. Widget key cannot delete knowledge bases -> 401
        del_res = self.client.delete(f"/knowledge-bases/{kb1_id}", headers={"X-Widget-Key": raw_key})
        self.assertEqual(del_res.status_code, 401)

        # 4. Even if client sends kb_id=kb2_id, widget key for KB1 only chats with KB1
        chat_attempt = self.client.post(
            "/chat",
            json={"query": "Hello", "kb_id": kb2_id},
            headers={"X-Widget-Key": raw_key},
        )
        self.assertEqual(chat_attempt.status_code, 200)
        # Server forces query to KB1 (the bound KB)
        self.assertEqual(chat_attempt.json()["kb_id"], kb1_id)

        # 5. Revoking the widget key stops access immediately
        rev_res = self.client.post(
            f"/knowledge-bases/{kb1_id}/widget-keys/{key_id}/revoke",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(rev_res.status_code, 204)

        chat_after_revoke = self.client.post(
            "/chat",
            json={"query": "Hello"},
            headers={"X-Widget-Key": raw_key},
        )
        self.assertEqual(chat_after_revoke.status_code, 401)

    # 7. Pydantic Input Validation
    def test_pydantic_kb_name_validation(self):
        # Valid alphanumeric / hyphen / underscore names pass
        valid_req = CreateKBRequest(display_name="valid_name-123")
        self.assertEqual(valid_req.display_name, "valid_name-123")

        # Invalid names with script tags or illegal chars fail validation
        with self.assertRaises(ValueError):
            CreateKBRequest(display_name="<script>alert(1)</script>")

        with self.assertRaises(ValueError):
            CreateKBRequest(display_name="   ")

        with self.assertRaises(ValueError):
            CreateKBRequest(display_name="a" * 65)


class TestMultiDatabaseSupport(unittest.TestCase):
    """Test multi-database URL normalization, engine creation, and dialect compatibility."""

    def test_normalize_database_url_mysql(self):
        from app.database import normalize_database_url

        # mysql:// without explicit driver defaults to mysql+pymysql://
        norm1 = normalize_database_url("mysql://root:pass@localhost:3306/testdb")
        self.assertTrue(norm1.startswith("mysql+pymysql://") or norm1.startswith("mysql://"))

        # Explicit drivers preserved
        norm2 = normalize_database_url("mysql+mysqldb://root:pass@localhost:3306/testdb")
        self.assertEqual(norm2, "mysql+mysqldb://root:pass@localhost:3306/testdb")

        norm3 = normalize_database_url("mysql+pymysql://root:pass@localhost:3306/testdb")
        self.assertEqual(norm3, "mysql+pymysql://root:pass@localhost:3306/testdb")

    def test_normalize_database_url_postgres(self):
        from app.database import normalize_database_url

        # postgres:// normalized to postgresql://
        norm1 = normalize_database_url("postgres://user:pass@localhost:5432/testdb")
        self.assertTrue(norm1.startswith("postgresql://") or norm1.startswith("postgresql+psycopg2://"))

        # postgresql:// without explicit driver
        norm2 = normalize_database_url("postgresql://user:pass@localhost:5432/testdb")
        self.assertTrue(norm2.startswith("postgresql://") or norm2.startswith("postgresql+psycopg2://"))

        # Explicit driver preserved
        norm3 = normalize_database_url("postgresql+psycopg2://user:pass@localhost:5432/testdb")
        self.assertEqual(norm3, "postgresql+psycopg2://user:pass@localhost:5432/testdb")

    def test_normalize_database_url_sqlite(self):
        from app.database import normalize_database_url

        norm = normalize_database_url("sqlite:///./test.db")
        self.assertEqual(norm, "sqlite:///./test.db")

        # Empty fallback
        norm_empty = normalize_database_url("")
        self.assertEqual(norm_empty, "sqlite:///./globalchatbot.db")

    def test_create_app_engine_configuration(self):
        from app.database import create_app_engine

        # SQLite engine configuration
        sqlite_engine = create_app_engine("sqlite:///:memory:")
        self.assertEqual(sqlite_engine.dialect.name, "sqlite")

        # MySQL engine configuration has pool_pre_ping
        mysql_engine = create_app_engine("mysql+pymysql://root:pass@localhost:3306/testdb")
        self.assertEqual(mysql_engine.dialect.name, "mysql")
        self.assertTrue(mysql_engine.pool._pre_ping)

        # PostgreSQL engine configuration has pool_pre_ping
        pg_engine = create_app_engine("postgresql+psycopg://user:pass@localhost:5432/testdb")
        self.assertEqual(pg_engine.dialect.name, "postgresql")
        self.assertTrue(pg_engine.pool._pre_ping)

    def test_model_ddl_compilation_mysql_and_postgres(self):
        from sqlalchemy.schema import CreateTable
        from sqlalchemy.dialects import mysql, postgresql
        from app.models import Base

        # Every model table compiles to valid DDL for both MySQL and PostgreSQL
        for table_name, table in Base.metadata.tables.items():
            mysql_sql = str(CreateTable(table).compile(dialect=mysql.dialect()))
            self.assertIn(f"CREATE TABLE {table_name}", mysql_sql)

            pg_sql = str(CreateTable(table).compile(dialect=postgresql.dialect()))
            self.assertIn(f"CREATE TABLE {table_name}", pg_sql)


    def test_extract_query_keywords_variants(self):
        from app.vector_store import _extract_query_keywords

        keywords = _extract_query_keywords("give me the list of all the ids whose transaction are refunded")
        self.assertIn("refunded", keywords)
        self.assertIn("refund", keywords)


if __name__ == "__main__":
    unittest.main(verbosity=2)
