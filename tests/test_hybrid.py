import unittest
from unittest.mock import patch

import numpy as np

from rag.bm25 import keyword_search
from rag.hybrid import hybrid_search, rerank_candidates
from rag.search import RepoIndex


class RerankCandidatesTests(unittest.TestCase):
    def test_matches_complete_tokens_instead_of_substrings(self):
        candidates = [
            (1.0, {"text": "def validate_user(value): return value", "name": "validate_user"}),
            (1.0, {"text": "def load_user_id(value): return value", "name": "load_user_id"}),
        ]
        results = rerank_candidates("id", candidates, top_k=2)
        self.assertEqual(results[0][1]["name"], "load_user_id")
        self.assertEqual(results[0][0], 4.0)
        self.assertEqual(results[1][0], 1.0)

    def test_query_punctuation_and_snake_case_are_tokenized(self):
        candidates = [
            (1.0, {"text": "def verify_password(password): return True", "name": "verify_password"}),
            (1.0, {"text": "def verify_user(user): return user", "name": "verify_user"}),
        ]
        results = rerank_candidates("verify_password()", candidates, top_k=2)
        self.assertEqual(results[0][1]["name"], "verify_password")

    def test_reranker_returns_no_results_for_non_positive_limit(self):
        candidate = (1.0, {"text": "def run(): pass", "name": "run"})
        self.assertEqual(rerank_candidates("run", [candidate], top_k=0), [])
        self.assertEqual(rerank_candidates("run", [candidate], top_k=-1), [])

    def test_hybrid_search_rejects_non_positive_result_and_pool_limits(self):
        with patch("rag.hybrid.get_repo_index") as get_index:
            self.assertEqual(hybrid_search("run", k=0), [])
            self.assertEqual(hybrid_search("run", k=-1), [])
            self.assertEqual(hybrid_search("run", candidate_pool_size=0), [])
            get_index.assert_not_called()

    def test_keyword_search_rejects_non_positive_limit(self):
        chunks = [{"text": "def run(): pass", "name": "run"}]
        self.assertEqual(keyword_search("run", chunks, k=0), [])
        self.assertEqual(keyword_search("run", chunks, k=-1), [])
        self.assertEqual(len(keyword_search("run", chunks, k=1)), 1)

    def test_blank_queries_short_circuit_before_index_or_embedding(self):
        with patch("rag.hybrid.get_repo_index") as get_index:
            self.assertEqual(hybrid_search("   \n"), [])
            get_index.assert_not_called()

        index = RepoIndex.__new__(RepoIndex)
        index.chunks = [{"text": "def run(): pass", "name": "run"}]
        index.matrix = np.ones((1, 2), dtype=float)
        with patch("rag.search.embed_text") as embed:
            self.assertEqual(index.search(" \t "), [])
            embed.assert_not_called()


if __name__ == "__main__":
    unittest.main()
