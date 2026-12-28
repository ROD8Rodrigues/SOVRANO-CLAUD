# Copyright © 2026 Christopher Chanquet — SOVRANO.

from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

from sovrano.domain.entities import MemoryRecord
from sovrano.domain.interfaces import MemoryRepository

logger = logging.getLogger(__name__)

TOKEN_PATTERN = re.compile(r"[0-9A-Za-zÀ-ÖØ-öø-ÿ]{2,}")
MAX_FTS_TOKENS = 12


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class SqliteMemoryRepository(MemoryRepository):
    def __init__(self, database_path: str | Path) -> None:
        self._path = Path(database_path)
        if str(self._path) != ":memory:":
            self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(str(self._path), check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        with self._lock:
            self._connection.execute("PRAGMA foreign_keys = ON")
            if str(self._path) != ":memory:":
                self._connection.execute("PRAGMA journal_mode = WAL")
            self._initialize_schema()

    def _initialize_schema(self) -> None:
        self._connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS memory_records (
                id TEXT PRIMARY KEY,
                content TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'fact',
                source TEXT,
                conversation_id TEXT,
                tags TEXT NOT NULL DEFAULT '[]',
                metadata TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                expires_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_memory_kind ON memory_records(kind);
            CREATE INDEX IF NOT EXISTS idx_memory_conversation ON memory_records(conversation_id);
            CREATE INDEX IF NOT EXISTS idx_memory_expires ON memory_records(expires_at);

            CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
                content,
                tags,
                tokenize = 'unicode61 remove_diacritics 2'
            );

            CREATE TABLE IF NOT EXISTS memory_embeddings (
                record_id TEXT PRIMARY KEY,
                vector TEXT NOT NULL,
                model TEXT,
                dimensions INTEGER,
                FOREIGN KEY(record_id) REFERENCES memory_records(id) ON DELETE CASCADE
            );

            CREATE TRIGGER IF NOT EXISTS memory_records_ai AFTER INSERT ON memory_records BEGIN
                INSERT INTO memory_fts(rowid, content, tags) VALUES (new.rowid, new.content, new.tags);
            END;
            CREATE TRIGGER IF NOT EXISTS memory_records_ad AFTER DELETE ON memory_records BEGIN
                DELETE FROM memory_fts WHERE rowid = old.rowid;
            END;
            CREATE TRIGGER IF NOT EXISTS memory_records_au AFTER UPDATE ON memory_records BEGIN
                DELETE FROM memory_fts WHERE rowid = old.rowid;
                INSERT INTO memory_fts(rowid, content, tags) VALUES (new.rowid, new.content, new.tags);
            END;
            """
        )
        self._connection.commit()

    def _row_to_record(self, row: sqlite3.Row) -> MemoryRecord:
        return MemoryRecord(
            id=row["id"],
            content=row["content"],
            kind=row["kind"],
            source=row["source"],
            conversation_id=row["conversation_id"],
            tags=json.loads(row["tags"] or "[]"),
            metadata=json.loads(row["metadata"] or "{}"),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            expires_at=row["expires_at"],
        )

    def add(self, record: MemoryRecord) -> MemoryRecord:
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO memory_records
                    (id, content, kind, source, conversation_id, tags, metadata, created_at, updated_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.content,
                    record.kind,
                    record.source,
                    record.conversation_id,
                    json.dumps(record.tags, ensure_ascii=False),
                    json.dumps(record.metadata, ensure_ascii=False),
                    record.created_at,
                    record.updated_at,
                    record.expires_at,
                ),
            )
            self._connection.commit()
        return record

    def get(self, record_id: str) -> MemoryRecord | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM memory_records WHERE id = ?", (record_id,)
            ).fetchone()
        return self._row_to_record(row) if row else None

    def _build_filter_clause(
        self,
        *,
        kind: str | None,
        conversation_id: str | None,
        alias: str = "memory_records",
    ) -> tuple[str, list[object]]:
        clauses = ["(expires_at IS NULL OR expires_at > ?)"]
        parameters: list[object] = [utc_now_iso()]
        if kind:
            clauses.append(f"{alias}.kind = ?")
            parameters.append(kind)
        if conversation_id:
            clauses.append(f"{alias}.conversation_id = ?")
            parameters.append(conversation_id)
        return " AND ".join(clauses), parameters

    def list(
        self,
        *,
        kind: str | None = None,
        conversation_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[MemoryRecord]:
        clause, parameters = self._build_filter_clause(kind=kind, conversation_id=conversation_id)
        parameters.extend([max(1, limit), max(0, offset)])
        with self._lock:
            rows = self._connection.execute(
                f"SELECT * FROM memory_records WHERE {clause} "
                "ORDER BY created_at DESC LIMIT ? OFFSET ?",
                parameters,
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def update(self, record: MemoryRecord) -> MemoryRecord | None:
        with self._lock:
            cursor = self._connection.execute(
                """
                UPDATE memory_records
                SET content = ?, kind = ?, source = ?, conversation_id = ?, tags = ?,
                    metadata = ?, updated_at = ?, expires_at = ?
                WHERE id = ?
                """,
                (
                    record.content,
                    record.kind,
                    record.source,
                    record.conversation_id,
                    json.dumps(record.tags, ensure_ascii=False),
                    json.dumps(record.metadata, ensure_ascii=False),
                    record.updated_at,
                    record.expires_at,
                    record.id,
                ),
            )
            self._connection.commit()
            if cursor.rowcount == 0:
                return None
        return record

    def delete(self, record_id: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM memory_records WHERE id = ?", (record_id,)
            )
            self._connection.execute(
                "DELETE FROM memory_embeddings WHERE record_id = ?", (record_id,)
            )
            self._connection.commit()
        return cursor.rowcount > 0

    def delete_filtered(
        self,
        *,
        kind: str | None = None,
        conversation_id: str | None = None,
    ) -> int:
        clauses: list[str] = []
        parameters: list[object] = []
        if kind:
            clauses.append("kind = ?")
            parameters.append(kind)
        if conversation_id:
            clauses.append("conversation_id = ?")
            parameters.append(conversation_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock:
            if kind or conversation_id:
                ids = [
                    row["id"]
                    for row in self._connection.execute(
                        f"SELECT id FROM memory_records{where}", parameters
                    ).fetchall()
                ]
            else:
                ids = [
                    row["id"]
                    for row in self._connection.execute("SELECT id FROM memory_records").fetchall()
                ]
            if not ids:
                return 0
            placeholders = ",".join("?" for _ in ids)
            self._connection.execute(
                f"DELETE FROM memory_embeddings WHERE record_id IN ({placeholders})", ids
            )
            cursor = self._connection.execute(
                f"DELETE FROM memory_records WHERE id IN ({placeholders})", ids
            )
            self._connection.commit()
        return cursor.rowcount

    def _fts_query(self, query: str) -> str | None:
        tokens: list[str] = []
        seen: set[str] = set()
        for token in TOKEN_PATTERN.findall(query.lower()):
            if token in seen:
                continue
            seen.add(token)
            tokens.append(token)
            if len(tokens) >= MAX_FTS_TOKENS:
                break
        if not tokens:
            return None
        return " OR ".join(f'"{token.replace(chr(34), chr(34) * 2)}"' for token in tokens)

    def search_fts(
        self,
        query: str,
        *,
        kind: str | None = None,
        conversation_id: str | None = None,
        limit: int = 100,
    ) -> list[tuple[MemoryRecord, float]]:
        fts_query = self._fts_query(query)
        if not fts_query:
            return []
        clause, parameters = self._build_filter_clause(kind=kind, conversation_id=conversation_id)
        with self._lock:
            rows = self._connection.execute(
                f"""
                SELECT memory_records.*, -bm25(memory_fts) AS rank
                FROM memory_fts
                JOIN memory_records ON memory_records.rowid = memory_fts.rowid
                WHERE memory_fts MATCH ? AND {clause}
                ORDER BY rank DESC
                LIMIT ?
                """,
                [fts_query, *parameters, max(1, limit)],
            ).fetchall()
        return [(self._row_to_record(row), float(row["rank"] or 0.0)) for row in rows]

    def get_embeddings(self) -> dict[str, list[float]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT record_id, vector FROM memory_embeddings"
            ).fetchall()
        embeddings: dict[str, list[float]] = {}
        for row in rows:
            try:
                embeddings[row["record_id"]] = [float(value) for value in json.loads(row["vector"])]
            except (TypeError, ValueError, json.JSONDecodeError):
                logger.warning("Embedding inválido ignorado para registro de memória.")
        return embeddings

    def set_embedding(self, record_id: str, vector: list[float], model: str) -> None:
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO memory_embeddings (record_id, vector, model, dimensions)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(record_id) DO UPDATE SET
                    vector = excluded.vector,
                    model = excluded.model,
                    dimensions = excluded.dimensions
                """,
                (record_id, json.dumps(vector), model, len(vector)),
            )
            self._connection.commit()

    def delete_embedding(self, record_id: str) -> None:
        with self._lock:
            self._connection.execute(
                "DELETE FROM memory_embeddings WHERE record_id = ?", (record_id,)
            )
            self._connection.commit()

    def count(self) -> int:
        with self._lock:
            row = self._connection.execute(
                "SELECT COUNT(*) AS total FROM memory_records WHERE expires_at IS NULL OR expires_at > ?",
                (utc_now_iso(),),
            ).fetchone()
        return int(row["total"]) if row else 0

    def purge_expired(self) -> int:
        now = utc_now_iso()
        with self._lock:
            ids = [
                row["id"]
                for row in self._connection.execute(
                    "SELECT id FROM memory_records WHERE expires_at IS NOT NULL AND expires_at <= ?",
                    (now,),
                ).fetchall()
            ]
            if not ids:
                return 0
            placeholders = ",".join("?" for _ in ids)
            self._connection.execute(
                f"DELETE FROM memory_embeddings WHERE record_id IN ({placeholders})", ids
            )
            cursor = self._connection.execute(
                f"DELETE FROM memory_records WHERE id IN ({placeholders})", ids
            )
            self._connection.commit()
        return cursor.rowcount

    def close(self) -> None:
        with self._lock:
            self._connection.close()
