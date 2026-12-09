"""Conversational multi-turn RAG tests (query contextualization, cache isolation, and API wiring)."""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.rag.pipeline import (
    _fallback_contextualize_query,
    _normalize_history,
    chat,
)
from app.schemas.chat import ChatRequest
from app.services import cache as cache_svc
from tests.conftest import Base, app, test_engine


class TestConversationalRag(unittest.TestCase):
    """Verify follow-up queries preserve entity context and avoid cache poisoning."""

    @classmethod
    def setUpClass(cls):
        Base.metadata.create_all(bind=test_engine)
        cls.client = TestClient(app)

    def setUp(self):
        Base.metadata.drop_all(bind=test_engine)
        Base.metadata.create_all(bind=test_engine)

    def test_chat_request_accepts_optional_history_and_normalizes(self):
        req_empty = ChatRequest(query="What is Janumet XR?")
        self.assertEqual(req_empty.history, [])

        req_hist = ChatRequest(
            query="how can I buy this",
            history=[
                {"role": "user", "content": "provide me details about Jain you met XR"},
                {"role": "bot", "content": "Janumet XR® – Overview - Price: $249.99"},
            ],
        )
        self.assertEqual(len(req_hist.history), 2)
        normalized = _normalize_history([h.model_dump() for h in req_hist.history])
        self.assertEqual(
            normalized,
            [
                {"role": "user", "content": "provide me details about Jain you met XR"},
                {"role": "assistant", "content": "Janumet XR® – Overview - Price: $249.99"},
            ],
        )

    def test_fallback_contextualize_recovers_janumet_from_assistant_turn(self):
        recent = [
            {"role": "user", "content": "provide me details about Jain you met XR"},
            {
                "role": "assistant",
                "content": "Janumet XR® – Overview - Price: $249.99 (total price)",
            },
        ]
        rewritten = _fallback_contextualize_query("how can I buy this", recent)
        self.assertIn("Janumet XR", rewritten)
        self.assertIn("how can I buy this", rewritten)

    @patch("app.rag.pipeline.set_cached_answer")
    @patch("app.rag.pipeline.get_cached_answer")
    @patch("app.rag.pipeline.search")
    @patch("app.rag.pipeline.embed_text")
    @patch("app.rag.pipeline.get_groq_client")
    def test_followup_contextualizes_retrieval_caches_by_rewritten_query_and_passes_history(
        self,
        mock_groq_client,
        mock_embed,
        mock_search,
        mock_get_cache,
        mock_set_cache,
    ):
        mock_embed.return_value = [0.1, 0.2, 0.3]
        mock_get_cache.return_value = None
        mock_search.return_value = [
            {
                "text": "Product: Janumet XR | URL: https://telyrx.com/medications/janumet-xr | Price: $249.99",
                "score": 0.94,
                "metadata": {"source_file": "demo-telyrx-data.csv", "source_type": "csv", "rows": "213"},
            },
            {
                "text": "Product: Ozempic | URL: https://telyrx.com/medications/ozempic | Price: $1,149.99",
                "score": 0.51,
                "metadata": {"source_file": "demo-telyrx-data.csv", "source_type": "csv", "rows": "10"},
            },
        ]

        groq_instance = MagicMock()
        rewrite_resp = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="How can I buy Janumet XR?"))]
        )
        answer_resp = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content="Visit https://telyrx.com/medications/janumet-xr to order Janumet XR ($249.99)."
                    )
                )
            ]
        )
        groq_instance.chat.completions.create.side_effect = [rewrite_resp, answer_resp]
        mock_groq_client.return_value = groq_instance

        history = [
            {"role": "user", "content": "provide me details about Jain you met XR"},
            {
                "role": "assistant",
                "content": "Janumet XR® – Overview - Price: $249.99 (total price)",
            },
        ]

        result = chat(
            query="how can I buy this",
            collection_name="kb_test",
            history=history,
        )

        # Retrieval MUST embed and search the rewritten standalone query, not raw "how can I buy this"
        mock_embed.assert_called_once_with("How can I buy Janumet XR?")
        self.assertEqual(mock_search.call_args.kwargs["query_text"], "How can I buy Janumet XR?")

        # Cache read & write MUST be keyed on the contextualized standalone query (not raw "how can I buy this")
        mock_get_cache.assert_called_once_with(
            query="How can I buy Janumet XR?",
            query_embedding=[0.1, 0.2, 0.3],
            kb_id="kb_test",
        )
        mock_set_cache.assert_called_once()
        self.assertEqual(mock_set_cache.call_args.kwargs["query"], "How can I buy Janumet XR?")

        # Answer LLM call receives system prompt + conversation history + current context/question
        self.assertEqual(groq_instance.chat.completions.create.call_count, 2)
        answer_call_messages = groq_instance.chat.completions.create.call_args_list[1].kwargs["messages"]
        self.assertEqual(answer_call_messages[0]["role"], "system")
        self.assertEqual(answer_call_messages[1]["role"], "user")
        self.assertEqual(answer_call_messages[1]["content"], "provide me details about Jain you met XR")
        self.assertEqual(answer_call_messages[2]["role"], "assistant")
        self.assertIn("Janumet XR", answer_call_messages[2]["content"])
        self.assertEqual(answer_call_messages[3]["role"], "user")
        self.assertIn("Question: how can I buy this", answer_call_messages[3]["content"])

        self.assertIn("janumet-xr", result["answer"])
        self.assertEqual(result["query"], "how can I buy this")

    @patch("app.rag.pipeline.set_cached_answer")
    @patch("app.rag.pipeline.get_cached_answer")
    @patch("app.rag.pipeline.search")
    @patch("app.rag.pipeline.embed_text")
    @patch("app.rag.pipeline._contextualize_query")
    @patch("app.rag.pipeline.get_groq_client")
    def test_unresolved_ambiguous_followup_skips_cache(
        self,
        mock_groq_client,
        mock_contextualize,
        mock_embed,
        mock_search,
        mock_get_cache,
        mock_set_cache,
    ):
        mock_contextualize.return_value = "how can I buy this"
        mock_embed.return_value = [0.1, 0.2]
        mock_search.return_value = [
            {
                "text": "Product: Janumet XR | Price: $249.99",
                "score": 0.9,
                "metadata": {"source_file": "demo.csv", "source_type": "csv"},
            }
        ]
        groq_instance = MagicMock()
        groq_instance.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Visit Janumet XR page."))]
        )
        mock_groq_client.return_value = groq_instance

        chat(
            query="how can I buy this",
            collection_name="kb_test",
            history=[{"role": "user", "content": "details"}],
        )

        mock_get_cache.assert_not_called()
        mock_set_cache.assert_not_called()

    def test_cache_level2_skips_stale_prompt_version_and_prunes_expired(self):
        fake_redis = MagicMock()
        fake_redis.hgetall.side_effect = [
            {},  # Level 1 miss
            {
                b"answer": b"Fresh matching answer",
                b"sources": b"[]",
                b"query_normalized": b"janumet xr price",
                b"kb_id": b"kb_1",
            },
        ]
        stale_key = b"semcache:exact:kb_1:stale"
        expired_key = b"semcache:exact:kb_1:expired"
        fresh_key = b"semcache:exact:kb_1:fresh"
        fake_redis.smembers.return_value = {stale_key, expired_key, fresh_key}

        emb_bytes = cache_svc._embedding_to_bytes([1.0, 0.0, 0.0])
        pipe = MagicMock()

        def _hmget(key, fields):
            pipe._keys.append(key)
            return pipe

        pipe._keys = []
        pipe.hmget.side_effect = _hmget

        def _execute():
            out = []
            for k in pipe._keys:
                if k == stale_key:
                    out.append([emb_bytes, b"old_prompt_ver", settings.GROQ_MODEL.encode()])
                elif k == expired_key:
                    out.append([None, None, None])
                else:
                    out.append([
                        emb_bytes,
                        cache_svc._PROMPT_VERSION.encode(),
                        settings.GROQ_MODEL.encode(),
                    ])
            return out

        pipe.execute.side_effect = _execute
        fake_redis.pipeline.return_value = pipe

        with patch.object(cache_svc, "_get_client", return_value=fake_redis), \
             patch.object(settings, "SEMANTIC_CACHE_ENABLED", True), \
             patch.object(settings, "SEMANTIC_CACHE_THRESHOLD", 0.95):
            hit = cache_svc.get_cached_answer("janumet xr cost", [1.0, 0.0, 0.0], "kb_1")

        self.assertIsNotNone(hit)
        self.assertEqual(hit["answer"], "Fresh matching answer")
        self.assertEqual(hit["cache_hit_type"], "semantic")
        fake_redis.srem.assert_called_once_with(cache_svc._index_key("kb_1"), expired_key)

    @patch("app.rag.pipeline.set_cached_answer")
    @patch("app.rag.pipeline.get_cached_answer")
    @patch("app.rag.pipeline.search")
    @patch("app.rag.pipeline.embed_text")
    @patch("app.rag.pipeline.get_groq_client")
    def test_single_turn_still_uses_cache_and_skips_rewrite(
        self,
        mock_groq_client,
        mock_embed,
        mock_search,
        mock_get_cache,
        mock_set_cache,
    ):
        mock_embed.return_value = [0.1, 0.2]
        mock_get_cache.return_value = None
        mock_search.return_value = [
            {
                "text": "Product: Janumet XR | Price: $249.99",
                "score": 0.9,
                "metadata": {"source_file": "demo.csv", "source_type": "csv"},
            }
        ]
        groq_instance = MagicMock()
        groq_instance.chat.completions.create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="Janumet XR costs $249.99."))]
        )
        mock_groq_client.return_value = groq_instance

        res = chat(query="What is Janumet XR?", collection_name="kb_test")

        # Only 1 LLM call (answer generation, no rewrite needed)
        self.assertEqual(groq_instance.chat.completions.create.call_count, 1)
        mock_get_cache.assert_called_once()
        mock_set_cache.assert_called_once()
        self.assertEqual(res["answer"], "Janumet XR costs $249.99.")

    @patch("app.api.routes.knowledge_bases.ensure_collection")
    @patch("app.api.routes.chat.rag_chat")
    def test_chat_endpoint_forwards_normalized_history(self, mock_rag_chat, mock_ensure_col):
        mock_ensure_col.return_value = "kb_mocked"
        mock_rag_chat.return_value = {
            "answer": "Visit https://telyrx.com/medications/janumet-xr",
            "sources": [],
            "query": "how can I buy this",
        }

        reg = self.client.post(
            "/auth/register",
            json={"email": "conv@tenant.com", "password": "Password123!"},
        )
        token = reg.json()["access_token"]
        kb_res = self.client.post(
            "/knowledge-bases",
            json={"display_name": "meds_kb"},
            headers={"Authorization": f"Bearer {token}"},
        )
        kb_id = kb_res.json()["id"]

        res = self.client.post(
            "/chat",
            json={
                "query": "how can I buy this",
                "kb_id": kb_id,
                "history": [
                    {"role": "user", "content": "tell me about Janumet XR"},
                    {"role": "bot", "content": "Janumet XR® – Overview"},
                ],
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            mock_rag_chat.call_args.kwargs["history"],
            [
                {"role": "user", "content": "tell me about Janumet XR"},
                {"role": "assistant", "content": "Janumet XR® – Overview"},
            ],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
