"""One-time, read-only PostgreSQL catalog import using the local libpq client."""

from __future__ import annotations

import ctypes
from ctypes.util import find_library
import os
from pathlib import Path
from collections import defaultdict

from model import Attribute, Diagram, Entity, Relationship


TABLES_SQL = """
SELECT n.nspname AS schema_name, c.relname AS table_name, c.oid::text AS table_oid
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p')
  AND n.nspname <> 'information_schema'
  AND LEFT(n.nspname, 3) <> 'pg_'
ORDER BY n.nspname, c.relname
"""

COLUMNS_SQL = """
SELECT c.oid::text AS table_oid, a.attnum::text AS attnum,
       a.attname AS column_name,
       pg_catalog.format_type(a.atttypid, a.atttypmod) AS data_type,
       CASE WHEN a.attnotnull THEN 'false' ELSE 'true' END AS nullable,
       COALESCE(pg_catalog.pg_get_expr(d.adbin, d.adrelid), '') AS default_value
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
WHERE c.relkind IN ('r', 'p') AND a.attnum > 0 AND NOT a.attisdropped
  AND n.nspname <> 'information_schema'
  AND LEFT(n.nspname, 3) <> 'pg_'
ORDER BY c.oid, a.attnum
"""

PRIMARY_KEYS_SQL = """
SELECT con.conrelid::text AS table_oid, key.attnum::text AS attnum
FROM pg_catalog.pg_constraint con
CROSS JOIN LATERAL unnest(con.conkey) AS key(attnum)
WHERE con.contype = 'p'
"""

FOREIGN_KEYS_SQL = """
SELECT con.oid::text AS constraint_oid, con.conname AS constraint_name,
       con.conrelid::text AS source_oid, con.confrelid::text AS target_oid,
       src.attnum::text AS source_attnum, dst.attnum::text AS target_attnum,
       src.ordinality::text AS position
FROM pg_catalog.pg_constraint con
CROSS JOIN LATERAL unnest(con.conkey) WITH ORDINALITY AS src(attnum, ordinality)
JOIN LATERAL unnest(con.confkey) WITH ORDINALITY AS dst(attnum, ordinality)
  ON dst.ordinality = src.ordinality
WHERE con.contype = 'f'
ORDER BY con.oid, src.ordinality
"""


def _candidate_libraries() -> list[str]:
    candidates = []
    if os.getenv("LIBPQ_PATH"):
        candidates.append(os.environ["LIBPQ_PATH"])
    if os.name == "nt":
        program_files = Path(os.environ.get("ProgramFiles", "C:/Program Files"))
        for parent in (program_files / "PostgreSQL",):
            if parent.is_dir():
                candidates.extend(str(p) for p in parent.glob("*/bin/libpq.dll"))
        candidates.append(str(program_files / "PremiumSoft" / "Navicat Data Modeler Essentials 3" / "libpq.dll"))
    found = find_library("pq")
    if found:
        candidates.append(found)
    return candidates


class LibPQ:
    def __init__(self) -> None:
        self._dll_dir = None
        self.lib = None
        for path in _candidate_libraries():
            try:
                if os.name == "nt" and Path(path).is_absolute():
                    self._dll_dir = os.add_dll_directory(str(Path(path).parent))
                self.lib = ctypes.CDLL(path)
                break
            except OSError:
                if self._dll_dir:
                    self._dll_dir.close()
                    self._dll_dir = None
        if self.lib is None:
            raise RuntimeError("libpq was not found. Install PostgreSQL client tools or set LIBPQ_PATH to libpq.dll.")
        self._bind("PQconnectdbParams", ctypes.c_void_p, [ctypes.POINTER(ctypes.c_char_p), ctypes.POINTER(ctypes.c_char_p), ctypes.c_int])
        self._bind("PQstatus", ctypes.c_int, [ctypes.c_void_p])
        self._bind("PQerrorMessage", ctypes.c_char_p, [ctypes.c_void_p])
        self._bind("PQexec", ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_char_p])
        self._bind("PQresultStatus", ctypes.c_int, [ctypes.c_void_p])
        self._bind("PQresultErrorMessage", ctypes.c_char_p, [ctypes.c_void_p])
        self._bind("PQntuples", ctypes.c_int, [ctypes.c_void_p])
        self._bind("PQnfields", ctypes.c_int, [ctypes.c_void_p])
        self._bind("PQfname", ctypes.c_char_p, [ctypes.c_void_p, ctypes.c_int])
        self._bind("PQgetisnull", ctypes.c_int, [ctypes.c_void_p, ctypes.c_int, ctypes.c_int])
        self._bind("PQgetvalue", ctypes.c_char_p, [ctypes.c_void_p, ctypes.c_int, ctypes.c_int])
        self._bind("PQclear", None, [ctypes.c_void_p])
        self._bind("PQfinish", None, [ctypes.c_void_p])

    def _bind(self, name: str, result, arguments) -> None:
        func = getattr(self.lib, name)
        func.restype = result
        func.argtypes = arguments

    def connect(self, *, host: str, port: str, dbname: str, user: str,
                password: str, sslmode: str) -> "PGConnection":
        options = {
            "host": host, "port": port, "dbname": dbname, "user": user,
            "password": password, "sslmode": sslmode, "connect_timeout": "10",
        }
        keys = (ctypes.c_char_p * (len(options) + 1))()
        values = (ctypes.c_char_p * (len(options) + 1))()
        for i, (key, value) in enumerate(options.items()):
            keys[i] = key.encode("ascii")
            values[i] = value.encode("utf-8")
        connection = self.lib.PQconnectdbParams(keys, values, 0)
        if not connection:
            raise RuntimeError("PostgreSQL connection allocation failed")
        if self.lib.PQstatus(connection) != 0:
            error = self.lib.PQerrorMessage(connection)
            self.lib.PQfinish(connection)
            raise RuntimeError((error or b"PostgreSQL connection failed").decode("utf-8", "replace").strip())
        return PGConnection(self.lib, connection)


class PGConnection:
    def __init__(self, lib, pointer: int) -> None:
        self.lib = lib
        self.pointer = pointer

    def close(self) -> None:
        if self.pointer:
            self.lib.PQfinish(self.pointer)
            self.pointer = None

    def __enter__(self) -> "PGConnection":
        return self

    def __exit__(self, *_args) -> None:
        self.close()

    def query(self, sql: str) -> list[dict[str, str]]:
        result = self.lib.PQexec(self.pointer, sql.encode("utf-8"))
        if not result:
            error = self.lib.PQerrorMessage(self.pointer)
            raise RuntimeError((error or b"PostgreSQL query failed").decode("utf-8", "replace").strip())
        try:
            status = self.lib.PQresultStatus(result)
            if status not in (1, 2):  # command OK or tuples OK
                error = self.lib.PQresultErrorMessage(result)
                raise RuntimeError((error or b"PostgreSQL query failed").decode("utf-8", "replace").strip())
            names = [self.lib.PQfname(result, col).decode("utf-8", "replace")
                     for col in range(self.lib.PQnfields(result))]
            return [
                {name: ("" if self.lib.PQgetisnull(result, row, col)
                        else self.lib.PQgetvalue(result, row, col).decode("utf-8", "replace"))
                 for col, name in enumerate(names)}
                for row in range(self.lib.PQntuples(result))
            ]
        finally:
            self.lib.PQclear(result)


def build_diagram(tables: list[dict[str, str]], columns: list[dict[str, str]],
                  primary_keys: list[dict[str, str]], foreign_keys: list[dict[str, str]],
                  *, database: str, schemas: set[str] | None = None) -> Diagram:
    selected = [row for row in tables if schemas is None or row["schema_name"] in schemas]
    if schemas and not selected:
        raise ValueError("No tables found in the selected schemas")
    diagram = Diagram(title=f"{database} model", imported_from=f"PostgreSQL snapshot: {database}")
    by_oid: dict[str, Entity] = {}
    attr_by_key: dict[tuple[str, str], Attribute] = {}
    primary = {(row["table_oid"], row["attnum"]) for row in primary_keys}
    for table in selected:
        entity = Entity(
            name=table["table_name"], schema=table["schema_name"],
        )
        diagram.entities.append(entity)
        by_oid[table["table_oid"]] = entity
    for row in columns:
        entity = by_oid.get(row["table_oid"])
        if entity is None:
            continue
        attr = Attribute(
            name=row["column_name"], data_type=row["data_type"],
            nullable=row["nullable"] == "true",
            primary_key=(row["table_oid"], row["attnum"]) in primary,
            default=row["default_value"],
        )
        entity.attributes.append(attr)
        attr_by_key[(row["table_oid"], row["attnum"])] = attr
    next_y = 60
    for start in range(0, len(diagram.entities), 4):
        row = diagram.entities[start:start + 4]
        for offset, entity in enumerate(row):
            entity.x = 60 + offset * 310
            entity.y = next_y
        tallest = max((38 + max(1, len(entity.attributes)) * 23 + 15 for entity in row), default=0)
        next_y += tallest + 90
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in foreign_keys:
        grouped[row["constraint_oid"]].append(row)
    for rows in grouped.values():
        rows.sort(key=lambda row: int(row["position"]))
        first = rows[0]
        source = by_oid.get(first["source_oid"])
        target = by_oid.get(first["target_oid"])
        if not source or not target:
            continue
        diagram.relationships.append(Relationship(
            source_id=source.id, target_id=target.id, name=first["constraint_name"],
            source_cardinality="many", target_cardinality="one",
            source_attributes=[attr_by_key[(r["source_oid"], r["source_attnum"])].id for r in rows
                               if (r["source_oid"], r["source_attnum"]) in attr_by_key],
            target_attributes=[attr_by_key[(r["target_oid"], r["target_attnum"])].id for r in rows
                               if (r["target_oid"], r["target_attnum"]) in attr_by_key],
        ))
    diagram.validate()
    return diagram


def import_postgres(*, host: str, port: str, dbname: str, user: str, password: str,
                    sslmode: str = "prefer", schemas: set[str] | None = None) -> Diagram:
    client = LibPQ()
    with client.connect(host=host, port=port, dbname=dbname, user=user,
                        password=password, sslmode=sslmode) as connection:
        connection.query("BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        tables = connection.query(TABLES_SQL)
        columns = connection.query(COLUMNS_SQL)
        primary_keys = connection.query(PRIMARY_KEYS_SQL)
        foreign_keys = connection.query(FOREIGN_KEYS_SQL)
        connection.query("COMMIT")
    return build_diagram(tables, columns, primary_keys, foreign_keys,
                         database=dbname, schemas=schemas)
