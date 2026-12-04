from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

import psycopg
from fastapi import Depends, Request
from psycopg.rows import dict_row

from .settings import Settings


def connect(database_url: str):
    return psycopg.connect(database_url, autocommit=True, row_factory=dict_row)


def database(request: Request) -> Iterator[psycopg.Connection]:
    with connect(request.app.state.database_url) as connection:
        yield connection


Database = Annotated[psycopg.Connection, Depends(database)]


def migrate(database_url: str) -> None:
    migrations = Path(__file__).with_name("migrations")
    with connect(database_url) as connection, connection.transaction():
        connection.execute("SELECT pg_advisory_xact_lock(53005001)")
        connection.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY)")
        applied = {row["version"] for row in connection.execute("SELECT version FROM schema_migrations")}
        for path in sorted(migrations.glob("*.sql")):
            if path.name in applied:
                continue
            connection.execute(path.read_text(encoding="utf-8"))
            connection.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.name,))


if __name__ == "__main__":
    migrate(Settings.from_environment().database_url)
