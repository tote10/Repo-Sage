import unittest

from rag.ask import parse_structured_response


class StructuredResponseParsingTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
