import unittest

from rag.ask import parse_structured_response


class StructuredResponseParsingTests(unittest.TestCase):
    def test_empty_retrieval_returns_without_calling_the_model(self):
        from rag.ask import ask

        with patch("rag.ask.hybrid_search", return_value=[]) as search:
            with patch("rag.ask.os.getenv") as getenv:
                result = ask("Where is authentication handled?")

        search.assert_called_once_with(
            "Where is authentication handled?", k=5, repo_path=None
        )
        getenv.assert_not_called()
        self.assertEqual(
            result,
            {
                "question": "Where is authentication handled?",
                "answer": "I don't know.",
                "sources": [],
                "confidence": 0.0,
                "citations": [],
                "chunks": [],
            },
        )

    def test_null_sources_are_treated_as_an_empty_list(self):
        result = parse_structured_response(
            '{"answer":"The handler validates input.","sources":null,"confidence":0.7}'
        )

        self.assertEqual(result.answer, "The handler validates input.")
        self.assertEqual(result.sources, [])
        self.assertEqual(result.confidence, 0.7)

    def test_non_list_sources_do_not_become_character_citations(self):
        result = parse_structured_response(
            '{"answer":"The handler validates input.","sources":"not-a-citation-list"}'
        )

        self.assertEqual(result.answer, "The handler validates input.")
        self.assertEqual(result.sources, [])



    def test_rejects_sources_outside_retrieved_context(self):
        from rag.ask import SourceCitation, validate_source_citations

        chunks = [{"file": "app/auth.py", "start_line": 10, "end_line": 20}]
        sources = [
            SourceCitation(file="app/auth.py", lines="12-15"),
            SourceCitation(file="secrets.txt", lines="1-2"),
            SourceCitation(file="app/auth.py", lines="21-22"),
        ]

        self.assertEqual(
            validate_source_citations(sources, chunks),
            [SourceCitation(file="app/auth.py", lines="12-15")],
        )

    def test_accepts_citations_covered_by_adjacent_retrieved_chunks(self):
        from rag.ask import SourceCitation, validate_source_citations

        chunks = [
            {"file": "app/auth.py", "start_line": 10, "end_line": 15},
            {"file": "app/auth.py", "start_line": 16, "end_line": 20},
        ]
        sources = [SourceCitation(file="app/auth.py", lines="12-18")]

        self.assertEqual(validate_source_citations(sources, chunks), sources)

    def test_rejects_citations_crossing_unretrieved_line_gaps(self):
        from rag.ask import SourceCitation, validate_source_citations

        chunks = [
            {"file": "app/auth.py", "start_line": 10, "end_line": 15},
            {"file": "app/auth.py", "start_line": 17, "end_line": 20},
        ]
        sources = [SourceCitation(file="app/auth.py", lines="12-18")]

        self.assertEqual(validate_source_citations(sources, chunks), [])

    def test_rejects_malformed_and_reversed_citation_ranges(self):
        from rag.ask import SourceCitation, validate_source_citations

        chunks = [{"file": "app/auth.py", "start_line": 1, "end_line": 30}]
        sources = [
            SourceCitation(file="app/auth.py", lines="abc"),
            SourceCitation(file="app/auth.py", lines="20-10"),
        ]

        self.assertEqual(validate_source_citations(sources, chunks), [])


if __name__ == "__main__":
    unittest.main()
