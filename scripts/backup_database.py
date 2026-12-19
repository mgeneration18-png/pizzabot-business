"""Create a consistent local database backup; encryption/remote storage is external."""
from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from urllib.parse import unquote, urlsplit

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")
BACKUP_DIR = Path(os.getenv("PIZZABOT_BACKUP_DIR", PROJECT_ROOT / "backups"))


def backup_sqlite(source: Path, destination: Path) -> None:
    source = source.expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError("SQLite database file does not exist")
    source_uri = source.as_uri() + "?mode=ro"
    src = sqlite3.connect(source_uri, uri=True)
    dst = sqlite3.connect(destination)
    try:
        with dst:
            src.backup(dst)
            check = dst.execute("PRAGMA integrity_check").fetchone()
            if not check or check[0] != "ok":
                raise RuntimeError("SQLite backup integrity check failed")
    finally:
        src.close()
        dst.close()


def backup_postgres(database_url: str, destination: Path) -> None:
    parsed = urlsplit(database_url.replace("postgresql+asyncpg://", "postgresql://", 1))
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.path.strip("/"):
        raise ValueError("DATABASE_URL must be a PostgreSQL DSN")
    pg_dump = shutil.which("pg_dump")
    if not pg_dump:
        raise RuntimeError("pg_dump is not installed")
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = unquote(parsed.password)
    command = [pg_dump, "--format=custom", "--no-owner", "--no-password",
               "--file", str(destination), "--host", parsed.hostname or "localhost",
               "--dbname", unquote(parsed.path.lstrip("/"))]
    if parsed.port:
        command.extend(["--port", str(parsed.port)])
    if parsed.username:
        command.extend(["--username", unquote(parsed.username)])
    completed = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
    env.pop("PGPASSWORD", None)
    if completed.returncode:
        raise RuntimeError("pg_dump failed; credentials and DSN were suppressed")


def main() -> int:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        scheme = urlsplit(database_url).scheme
        extension = ".dump" if scheme.startswith("postgres") else ".sqlite3"
    else:
        extension = ".sqlite3"
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"pizzabot-{stamp}{extension}"
    temporary = target.with_suffix(target.suffix + ".partial")
    try:
        if database_url and urlsplit(database_url).scheme.startswith("postgres"):
            backup_postgres(database_url, temporary)
        elif database_url:
            parsed = urlsplit(database_url)
            source = Path(unquote(parsed.path.lstrip("/")))
            if parsed.netloc:
                source = Path(f"//{parsed.netloc}{parsed.path}")
            backup_sqlite(source, temporary)
        else:
            backup_sqlite(Path(os.getenv("DATABASE_PATH", PROJECT_ROOT / "pizza.db")), temporary)
        temporary.replace(target)
        print(f"Database backup created: {target}")
        return 0
    except Exception as error:
        temporary.unlink(missing_ok=True)
        print(f"Database backup failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
