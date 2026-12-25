import tempfile
import unittest
from pathlib import Path

from rag.tools import grep


class GrepSandboxTests(unittest.TestCase):
    def test_searches_regular_files_inside_repository(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "module.py").write_text("SECRET_MARKER = True\\n", encoding="utf-8")

            result = grep("SECRET_MARKER", repo_path=root)

            self.assertIn("module.py:1: SECRET_MARKER = True", result)

    def test_does_not_read_file_symlink_outside_repository(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "repo"
            root.mkdir()
            outside = Path(directory) / "private.txt"
            outside.write_text("OUTSIDE_SECRET_MARKER\\n", encoding="utf-8")
            link = root / "linked.txt"
            try:
                link.symlink_to(outside)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are unavailable on this platform")

            result = grep("OUTSIDE_SECRET_MARKER", repo_path=root)

            self.assertNotIn("OUTSIDE_SECRET_MARKER", result)
            self.assertIn("No matches found", result)


if __name__ == "__main__":
    unittest.main()
