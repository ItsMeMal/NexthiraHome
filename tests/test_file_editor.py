import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from nexthira_home import file_editor


class FileEditorTests(unittest.TestCase):
    def test_write_creates_backup_before_overwrite(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / "config.yaml"
            target.write_text("old: true\n", encoding="utf-8")
            backups = root / "backups"
            with patch.dict(os.environ, {"NEXTHIRA_FILE_BACKUP_DIR": str(backups)}):
                result = file_editor.write_text_file(str(target), "old: false\n")
            self.assertTrue(result["backup_created"])
            self.assertEqual(target.read_text(encoding="utf-8"), "old: false\n")
            saved = list(backups.rglob("*.bak"))
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0].read_text(encoding="utf-8"), "old: true\n")
            self.assertEqual(saved[0].stat().st_mode & 0o777, 0o600)

    def test_unchanged_file_does_not_create_backup(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "unchanged.txt"
            target.write_text("same", encoding="utf-8")
            with patch.dict(os.environ, {"NEXTHIRA_FILE_BACKUP_DIR": str(Path(temporary) / "backups")}):
                result = file_editor.write_text_file(str(target), "same")
            self.assertFalse(result["backup_created"])
            self.assertFalse((Path(temporary) / "backups").exists())

    def test_rejects_large_files_and_contents(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "large.txt"
            target.write_bytes(b"x" * (file_editor.MAX_TEXT_FILE_BYTES + 1))
            with self.assertRaises(HTTPException) as read_error:
                file_editor.read_text_file(str(target))
            self.assertEqual(read_error.exception.status_code, 413)
            with self.assertRaises(HTTPException) as write_error:
                file_editor.write_text_file(str(target), "x")
            self.assertEqual(write_error.exception.status_code, 413)

    def test_rejects_symbolic_link(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / "real.txt"
            link = root / "link.txt"
            target.write_text("safe", encoding="utf-8")
            link.symlink_to(target)
            with self.assertRaises(HTTPException) as context:
                file_editor.read_text_file(str(link))
            self.assertEqual(context.exception.status_code, 400)

    def test_rejects_binary_or_invalid_utf8(self):
        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "binary.dat"
            target.write_bytes(b"\xff\xfe")
            with self.assertRaises(HTTPException) as context:
                file_editor.read_text_file(str(target))
            self.assertEqual(context.exception.status_code, 415)


if __name__ == "__main__":
    unittest.main()
