import unittest
from pathlib import Path
from uuid import uuid4

from fixflow.runtime.editing import (
    calculate_diff_stats,
    delete_text_in_file,
    insert_text_in_file,
    replace_pattern_in_file,
)


class EditingTests(unittest.TestCase):
    def test_insert_delete_and_pattern_replace_emit_expected_stats(self) -> None:
        repo = Path(".tmp-tests") / f"editing-{uuid4().hex}"
        repo.mkdir(parents=True, exist_ok=True)
        target = repo / "demo.txt"
        target.write_text("alpha\nbeta\ngamma\n", encoding="utf-8")

        insert_edit = insert_text_in_file(
            repository_path=repo,
            relative_path="demo.txt",
            anchor_text="alpha\n",
            text_to_insert="inserted\n",
            summary="Insert a new line after alpha.",
        )
        delete_edit = delete_text_in_file(
            repository_path=repo,
            relative_path="demo.txt",
            text_to_delete="beta\n",
            summary="Remove beta.",
        )
        pattern_edit = replace_pattern_in_file(
            repository_path=repo,
            relative_path="demo.txt",
            pattern=r"(?m)^gamma$",
            replacement="delta",
            summary="Rename gamma to delta.",
        )

        self.assertEqual(insert_edit.operation, "insert_after")
        self.assertEqual(insert_edit.lines_added, 1)
        self.assertEqual(insert_edit.lines_removed, 0)
        self.assertEqual(delete_edit.operation, "delete_text")
        self.assertEqual(delete_edit.lines_added, 0)
        self.assertEqual(delete_edit.lines_removed, 1)
        self.assertEqual(pattern_edit.operation, "replace_pattern")
        self.assertEqual(pattern_edit.lines_added, 1)
        self.assertEqual(pattern_edit.lines_removed, 1)

        stats = calculate_diff_stats([insert_edit, delete_edit, pattern_edit])
        self.assertEqual(stats.files_changed, 1)
        self.assertEqual(stats.lines_added, 2)
        self.assertEqual(stats.lines_removed, 2)
        self.assertEqual(target.read_text(encoding="utf-8"), "alpha\ninserted\ndelta\n")


if __name__ == "__main__":
    unittest.main()
