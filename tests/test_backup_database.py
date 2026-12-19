import sqlite3
import tempfile
import unittest
from pathlib import Path

from scripts.backup_database import backup_sqlite


class SQLiteBackupTests(unittest.TestCase):
    def test_backup_is_consistent_and_passes_integrity_check(self):
        with tempfile.TemporaryDirectory(prefix="pizzabot-backup-test-") as temp_dir:
            source = Path(temp_dir) / "source.sqlite3"
            backup = Path(temp_dir) / "backup.sqlite3"
            connection = sqlite3.connect(source)
            try:
                connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT)")
                connection.execute("INSERT INTO sample(value) VALUES ('preserved')")
                connection.commit()
            finally:
                connection.close()

            backup_sqlite(source, backup)

            connection = sqlite3.connect(backup)
            try:
                self.assertEqual(connection.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(connection.execute("SELECT value FROM sample").fetchone()[0], "preserved")
            finally:
                connection.close()


if __name__ == "__main__":
    unittest.main()
