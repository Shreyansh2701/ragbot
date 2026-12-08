"""Embedding model and vector dimension tests."""

import unittest

from app.core.config import settings
from app.rag.embeddings import embed_text, embed_texts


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


if __name__ == "__main__":
    unittest.main(verbosity=2)
