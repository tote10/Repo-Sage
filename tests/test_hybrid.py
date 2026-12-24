import unittest

from rag.hybrid import rerank_candidates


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


if __name__ == "__main__":
    unittest.main()
