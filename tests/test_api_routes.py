import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.api.routes import IndexRequest, reindex_codebase


class ReindexRouteTests(unittest.TestCase):
    def test_ask_rejects_missing_repository_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = str(Path(directory) / "missing")
            from fastapi import HTTPException
            from app.api.routes import AskRequest, ask_question

            with self.assertRaises(HTTPException) as raised:
                ask_question(AskRequest(question="Where is auth handled?", repo_path=missing))

        self.assertEqual(raised.exception.status_code, 400)

    def test_ask_rejects_file_as_repository_path(self):
        with tempfile.TemporaryDirectory() as directory:
            file_path = Path(directory) / "not-a-repository"
            file_path.write_text("not a directory", encoding="utf-8")
            from fastapi import HTTPException
            from app.api.routes import AskRequest, ask_question

            with self.assertRaises(HTTPException) as raised:
                ask_question(AskRequest(question="Where is auth handled?", repo_path=str(file_path)))

        self.assertEqual(raised.exception.status_code, 400)

    def test_ask_returns_structured_sources_and_uses_resolved_repository_path(self):
        from app.api.routes import AskRequest, ask_question
        from app.core.config import settings

        with tempfile.TemporaryDirectory() as directory:
            expected = {
                "question": "Where is authentication handled?",
                "answer": "Authentication is handled in auth.py.",
                "citations": ["auth.py:4-12"],
                "sources": [{"file": "auth.py", "line": 4, "lines": "4-12"}],
                "confidence": 0.85,
                "chunks": [{
                    "file": "auth.py",
                    "start_line": 4,
                    "end_line": 12,
                    "score": 0.91,
                    "citation": "auth.py:4-12",
                    "name": "authenticate",
                    "type": "function",
                }],
            }
            with patch("app.api.routes.ask", return_value=expected) as ask:
                result = ask_question(
                    AskRequest(question="Where is authentication handled?", repo_path=directory)
                )

        ask.assert_called_once_with(
            "Where is authentication handled?",
            k=settings.DEFAULT_TOP_K,
            repo_path=str(Path(directory).resolve()),
        )
        self.assertEqual(result.answer, expected["answer"])
        self.assertEqual(result.sources[0].file, "auth.py")
        self.assertEqual(result.chunks[0].name, "authenticate")
        self.assertEqual(result.confidence, 0.85)

    def test_reuses_cached_index_when_force_refresh_is_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("app.api.routes.clear_index") as clear_index, patch(
                "app.api.routes.get_repo_index",
                return_value=SimpleNamespace(chunks=[{}, {}]),
            ) as get_repo_index:
                result = reindex_codebase(
                    IndexRequest(repo_path=directory, force_refresh=False)
                )

        clear_index.assert_not_called()
        get_repo_index.assert_called_once_with(str(Path(directory)), force_refresh=False)
        self.assertEqual(result.chunks_indexed, 2)
        self.assertEqual(result.status, "success")

    def test_clears_and_rebuilds_index_when_force_refresh_is_enabled(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("app.api.routes.clear_index") as clear_index, patch(
                "app.api.routes.get_repo_index",
                return_value=SimpleNamespace(chunks=[{}]),
            ) as get_repo_index:
                result = reindex_codebase(
                    IndexRequest(repo_path=directory, force_refresh=True)
                )

        clear_index.assert_called_once_with(str(Path(directory)))
        get_repo_index.assert_called_once_with(str(Path(directory)), force_refresh=True)
        self.assertEqual(result.chunks_indexed, 1)


if __name__ == "__main__":
    unittest.main()
