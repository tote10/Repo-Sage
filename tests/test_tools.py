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




    def test_read_file_caps_output_and_preserves_line_numbers(self):
        from rag.tools import read_file

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "large.py").write_text("".join(f"line {i}\\n" for i in range(1, 2001)), encoding="utf-8")
            result = read_file("large.py", repo_path=root, start_line=1200, max_lines=3)
            self.assertEqual(result, "1200: line 1200\\n1201: line 1201\\n1202: line 1202\\n[Output truncated at 3 lines]")

    def test_read_file_rejects_non_positive_output_limit(self):
        from rag.tools import read_file

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "small.py").write_text("value = 1\\n", encoding="utf-8")
            self.assertEqual(read_file("small.py", repo_path=root, max_lines=0), "Error: max_lines must be at least 1.")


if __name__ == "__main__":
    unittest.main()
