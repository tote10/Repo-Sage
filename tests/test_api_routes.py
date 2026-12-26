import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.api.routes import IndexRequest, reindex_codebase


class ReindexRouteTests(unittest.TestCase):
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
