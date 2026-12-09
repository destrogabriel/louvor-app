import hashlib
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("backup_louvor", Path(__file__).with_name("backup_louvor.py"))
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)
CONN = dict(HOST="db.example.test", PORT="5432", NAME="postgres", USER="test", PASSWORD="fake-test-password")


class BackupTests(unittest.TestCase):
    def fake_run(self, args, **kwargs):
        if args[0] == "dump":
            self.assertNotIn(CONN["PASSWORD"], args)
            self.assertEqual(kwargs["env"]["PGPASSWORD"], CONN["PASSWORD"])
            self.assertEqual(args[1:3], ["--format=custom", "--schema=public"])
            Path(args[args.index("--file") + 1]).write_bytes(b"fake archive")
        if "--list" in args:
            toc = "\n".join(f"1; 0 0 TABLE DATA public {t} postgres" for t in backup.REQUIRED_TABLES)
            return subprocess.CompletedProcess(args, 0, stdout=toc.encode())
        return subprocess.CompletedProcess(args, 0)

    def test_backup_and_checksum(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(backup.subprocess, "run", side_effect=self.fake_run) as run:
            archive, checksum = backup.make_backup(CONN, ["dump", "restore"], Path(tmp))
            self.assertEqual(archive.read_bytes(), b"fake archive")
            self.assertEqual(checksum.read_text().split()[0], hashlib.sha256(archive.read_bytes()).hexdigest())
            self.assertEqual(len(list(Path(tmp).iterdir())), 2)
            self.assertEqual(run.call_count, 3)
            self.assertIn("--file=-", run.call_args.args[0])

    def test_failed_dump_leaves_no_partial_file(self):
        def fail(args, **kwargs):
            Path(args[args.index("--file") + 1]).write_bytes(b"incomplete")
            raise subprocess.CalledProcessError(1, args)
        with tempfile.TemporaryDirectory() as tmp, patch.object(backup.subprocess, "run", side_effect=fail):
            with self.assertRaises(subprocess.CalledProcessError):
                backup.make_backup(CONN, ["dump", "restore"], Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_missing_tables_rejects_archive(self):
        def missing(args, **kwargs):
            if "--list" in args:
                return subprocess.CompletedProcess(args, 0, stdout=b"TABLE DATA public wrong_table postgres")
            return self.fake_run(args, **kwargs)
        with tempfile.TemporaryDirectory() as tmp, patch.object(backup.subprocess, "run", side_effect=missing):
            with self.assertRaises(ValueError):
                backup.make_backup(CONN, ["dump", "restore"], Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_corrupt_archive_is_not_published(self):
        def corrupt(args, **kwargs):
            if "--file=-" in args:
                raise subprocess.CalledProcessError(1, args)
            return self.fake_run(args, **kwargs)
        with tempfile.TemporaryDirectory() as tmp, patch.object(backup.subprocess, "run", side_effect=corrupt):
            with self.assertRaises(subprocess.CalledProcessError):
                backup.make_backup(CONN, ["dump", "restore"], Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_backup_inside_repo_refused(self):
        with self.assertRaises(ValueError):
            backup.make_backup(CONN, ["dump", "restore"], backup.ROOT / "backups")


if __name__ == "__main__":
    unittest.main()
