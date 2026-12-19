"""Copy only the PizzaBot catalog into an empty PostgreSQL database.

By default this script only reports row counts. It copies the menu table only
when run with --confirm-transfer after the destination has been checked.
Test users and orders remain in the local SQLite file.
"""

import argparse
import asyncio
import sqlite3
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import DateTime, Numeric, select, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import DATABASE_PATH, DATABASE_URL
from app.database.db import TABLES, create_tables, engine, menu


def _convert_value(column, value):
    if value is None:
        return None
    if isinstance(column.type, Numeric):
        return Decimal(str(value))
    if isinstance(column.type, DateTime) and isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
    return value


def _sqlite_rows(source_path: Path, table_name: str, target_columns):
    with sqlite3.connect(source_path) as source:
        source.row_factory = sqlite3.Row
        source_columns = {row[1] for row in source.execute(f"PRAGMA table_info({table_name})")}
        if not source_columns:
            return []
        selected = [column.name for column in target_columns if column.name in source_columns]
        rows = source.execute(f"SELECT {', '.join(selected)} FROM {table_name}").fetchall()
        return [
            {column_name: row[column_name] for column_name in selected}
            for row in rows
        ]


def _counts(source_path: Path):
    with sqlite3.connect(source_path) as source:
        output = {}
        for table in TABLES:
            try:
                output[table.name] = source.execute(
                    f"SELECT COUNT(*) FROM {table.name}"
                ).fetchone()[0]
            except sqlite3.OperationalError:
                output[table.name] = 0
        return output


async def migrate(source_path: Path, confirm_transfer: bool):
    if not source_path.is_file():
        raise SystemExit(f"SQLite source database not found: {source_path}")

    counts = _counts(source_path)
    print("SQLite row counts (preview only):", ", ".join(f"{name}={count}" for name, count in counts.items()))
    if not confirm_transfer:
        print("Preview only. No data was copied. Only the menu catalog will be copied after explicit confirmation.")
        return

    if not DATABASE_URL or engine.dialect.name != "postgresql":
        raise SystemExit("Set DATABASE_URL to the Neon PostgreSQL connection string in .env first.")

    await create_tables()
    async with engine.begin() as connection:
        existing_counts = {}
        for table in TABLES:
            existing_counts[table.name] = await connection.scalar(
                select(text("COUNT(*)")).select_from(table)
            )
        if any(existing_counts.values()):
            raise SystemExit(
                "Destination PostgreSQL is not empty. Migration stopped without inserting data."
            )

        rows = _sqlite_rows(source_path, "menu", menu.columns)
        if rows:
            normalized = [
                {
                    name: _convert_value(menu.c[name], value)
                    for name, value in row.items()
                }
                for row in rows
            ]
            await connection.execute(menu.insert(), normalized)

        for table in TABLES:
            await connection.execute(text(
                f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                f"COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM {table.name}"
            ))

    print(f"Migration completed. Copied {len(rows)} menu items; test users and orders were not copied.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=DATABASE_PATH, help="SQLite file to copy (default: DATABASE_PATH)")
    parser.add_argument(
        "--confirm-transfer", action="store_true",
        help="Explicitly authorize transferring the menu catalog to DATABASE_URL.",
    )
    args = parser.parse_args()
    asyncio.run(migrate(Path(args.source).expanduser().resolve(), args.confirm_transfer))


if __name__ == "__main__":
    main()
