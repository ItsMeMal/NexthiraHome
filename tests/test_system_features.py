import io
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from nexthira_home import app_updates, backup_manager, database_manager, monitoring, server
from nexthira_home.network_diagnostics import validate_host
from nexthira_home.storage_manager import validate_mountpoint


class StorageFeatureTests(unittest.TestCase):
    def test_mountpoint_must_be_under_mnt(self):
        self.assertEqual(str(validate_mountpoint("/mnt/data/archive")), "/mnt/data/archive")
        for value in ("/etc", "/mnt/../etc", "/mnt", "/mnt/backup folder", "/mnt/storage#bad"):
            with self.subTest(value=value), self.assertRaises(HTTPException):
                validate_mountpoint(value)


class BackupFeatureTests(unittest.TestCase):
    def test_backup_and_restore_round_trip(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            (source / "config.txt").write_text("nexthira", encoding="utf-8")
            backup_dir = root / "backups"
            with patch.object(backup_manager, "BACKUP_DIR", backup_dir):
                created = backup_manager.create_system_backup(str(source))
                destination = root / "restore"
                result = backup_manager.restore_system_backup(created["filename"], str(destination), created["filename"])
            self.assertEqual(result["restored_files"], 1)
            self.assertEqual((destination / "source" / "config.txt").read_text(encoding="utf-8"), "nexthira")

    def test_restore_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            backup_dir = root / "backups"
            backup_dir.mkdir()
            filename = "unsafe__20261206T000000Z__deadbeef.tar.gz"
            archive_path = backup_dir / filename
            with tarfile.open(archive_path, "w:gz") as archive:
                info = tarfile.TarInfo("../outside.txt")
                data = b"unsafe"
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
            with patch.object(backup_manager, "BACKUP_DIR", backup_dir):
                with self.assertRaises(HTTPException):
                    backup_manager.restore_system_backup(filename, str(root / "restore"), filename)

    def test_backup_source_cannot_include_backup_destination(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            backup_dir = root / "backups" / "system"
            with patch.object(backup_manager, "BACKUP_DIR", backup_dir):
                with self.assertRaises(HTTPException):
                    backup_manager.validate_source(str(root))

    def test_database_backup_schedule_and_retention(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            database_backups = root / "database-backups"
            database_backups.mkdir()
            state_file = root / "schedules.json"
            old_name = "postgresql__app_db__20260101T000000Z.dump"
            old_archive = database_backups / old_name
            old_archive.write_bytes(b"old")
            other_archive = database_backups / "mariadb__other_db__20260101T000000Z.sql"
            other_archive.write_bytes(b"keep")
            import os, time
            os.utime(old_archive, (time.time() - 40 * 86400, time.time() - 40 * 86400))
            keep_archive = database_backups / "keep-me.txt"
            keep_archive.write_text("not a database backup")
            with patch.object(backup_manager, "STATE_FILE", state_file), \
                 patch.object(database_manager, "BACKUP_DIR", database_backups), \
                 patch.object(database_manager, "list_databases", return_value=["app_db"]):
                schedule = backup_manager.add_schedule("", 12, 30, "database", "postgresql", "app_db")
                removed = backup_manager.prune_database_backups(30, "postgresql", "app_db")
            self.assertEqual(schedule["type"], "database")
            self.assertEqual(schedule["database"], "app_db")
            self.assertEqual(removed, 1)
            self.assertFalse(old_archive.exists())
            self.assertTrue(keep_archive.exists())
            self.assertTrue(other_archive.exists())


class NetworkFeatureTests(unittest.TestCase):
    def test_hostname_validation(self):
        self.assertEqual(validate_host("example.com"), "example.com")
        self.assertEqual(validate_host("192.168.1.1"), "192.168.1.1")
        for value in ("-bad.example", "example.com;id", "bad host"):
            with self.subTest(value=value), self.assertRaises(HTTPException):
                validate_host(value)


class MonitoringFeatureTests(unittest.TestCase):
    def test_threshold_validation_and_persistence(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.object(monitoring, "DB_FILE", Path(temporary) / "metrics.sqlite3"):
                values = monitoring.update_thresholds({"cpu": 75, "temperature": 90})
                self.assertEqual(values["cpu"], 75.0)
                snapshot = monitoring.read_monitoring(24)
                self.assertEqual(snapshot["thresholds"]["temperature"], 90.0)
                with self.assertRaises(HTTPException):
                    monitoring.update_thresholds({"disk": 101})


class TerminalIsolationTests(unittest.TestCase):
    def test_systemd_terminal_runs_in_a_dedicated_transient_scope(self):
        env = {}
        with patch.object(server.os_compat, "detect_environment", return_value={"init_system": "systemd"}):
            with patch.object(server.shutil, "which", side_effect=lambda name: {
                "systemd-run": "/usr/bin/systemd-run",
                "sh": "/usr/bin/sh",
            }.get(name)):
                command, pid_file = server._terminal_launch_command("/bin/bash", env)
        try:
            self.assertIsNotNone(pid_file)
            self.assertEqual(command[0], "/usr/bin/systemd-run")
            self.assertIn("--scope", command)
            self.assertIn("--slice=nexthira-terminals.slice", command)
            self.assertTrue(any(item.startswith("--unit=nexthira-terminal-") and item.endswith(".scope") for item in command))
            self.assertEqual(command[-2:], ["/bin/bash", "-i"])
            self.assertEqual(env["NEXTHIRA_TERMINAL_PID_FILE"], pid_file)
        finally:
            if pid_file:
                Path(pid_file).unlink(missing_ok=True)

    def test_non_systemd_terminal_keeps_native_shell_launch(self):
        env = {}
        with patch.object(server.os_compat, "detect_environment", return_value={"init_system": "openrc"}):
            with patch.object(server.shutil, "which", return_value=None):
                command, pid_file = server._terminal_launch_command("/bin/bash", env)
        self.assertEqual(command, ["/bin/bash", "-i"])
        self.assertIsNone(pid_file)
        self.assertNotIn("NEXTHIRA_TERMINAL_PID_FILE", env)

class AppUpdateFeatureTests(unittest.TestCase):
    def test_installed_build_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "build.json"
            path.write_text('{"commit":"abc1234","installed_at":"2026-12-06T00:00:00Z"}', encoding="utf-8")
            with patch.object(app_updates, "BUILD_FILE", path):
                self.assertEqual(app_updates.installed_build()["commit"], "abc1234")


if __name__ == "__main__":
    unittest.main()
