from typing import Any

import asyncpg


async def insert(connection: asyncpg.Connection, table: str, rows: list[dict[str, Any]]) -> None:
    """Inserts rows that all have the same columns."""
    columns = list(rows[0])
    names = ", ".join(f'"{column}"' for column in columns)
    values = ", ".join(f"${index}" for index in range(1, len(columns) + 1))
    await connection.executemany(
        f"INSERT INTO {table} ({names}) VALUES ({values})",
        [[row[column] for column in columns] for row in rows],
    )
