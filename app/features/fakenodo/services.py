"""Small, persistent local store for the simulated deposition API."""

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app
from werkzeug.exceptions import Conflict, NotFound


class DepositionStore:
    @contextmanager
    def connection(self):
        default = Path(current_app.root_path).parent / "uploads" / "fakenodo" / "depositions.sqlite3"
        path = Path(current_app.config.get("FAKENODO_STORAGE_PATH", default))
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS depositions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    metadata TEXT NOT NULL,
                    doi TEXT,
                    created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
                );
                CREATE TABLE IF NOT EXISTS deposition_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    deposition_id INTEGER NOT NULL REFERENCES depositions(id) ON DELETE CASCADE,
                    filename TEXT NOT NULL,
                    content BLOB NOT NULL,
                    UNIQUE(deposition_id, filename)
                );
                """)
            with connection:
                yield connection
        finally:
            connection.close()

    def _get(self, connection, deposition_id):
        row = connection.execute("SELECT * FROM depositions WHERE id = ?", (deposition_id,)).fetchone()
        if row is None:
            raise NotFound("Deposition not found")
        files = connection.execute(
            "SELECT id, filename, content FROM deposition_files WHERE deposition_id = ? ORDER BY id",
            (deposition_id,),
        ).fetchall()
        return {
            "id": row["id"],
            "metadata": json.loads(row["metadata"]),
            "doi": row["doi"],
            "submitted": row["doi"] is not None,
            "state": "done" if row["doi"] else "unsubmitted",
            "created": row["created"],
            "files": [
                {
                    "id": file["id"],
                    "filename": file["filename"],
                    "filesize": len(file["content"]),
                    "checksum": "md5:" + hashlib.md5(file["content"], usedforsecurity=False).hexdigest(),
                }
                for file in files
            ],
        }

    def create(self, metadata):
        with self.connection() as connection:
            cursor = connection.execute("INSERT INTO depositions(metadata) VALUES (?)", (json.dumps(metadata),))
            return self._get(connection, cursor.lastrowid)

    def get(self, deposition_id):
        with self.connection() as connection:
            return self._get(connection, deposition_id)

    def list(self):
        with self.connection() as connection:
            return [
                self._get(connection, row[0]) for row in connection.execute("SELECT id FROM depositions ORDER BY id")
            ]

    def upload(self, deposition_id, filename, content):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            deposition = self._get(connection, deposition_id)
            if deposition["submitted"]:
                raise Conflict("Published depositions cannot be changed")
            if any(file["filename"] == filename for file in deposition["files"]):
                raise Conflict("A file with this name already exists")
            cursor = connection.execute(
                "INSERT INTO deposition_files(deposition_id, filename, content) VALUES (?, ?, ?)",
                (deposition_id, filename, content),
            )
            return next(
                file for file in self._get(connection, deposition_id)["files"] if file["id"] == cursor.lastrowid
            )

    def download(self, deposition_id, file_id):
        with self.connection() as connection:
            row = connection.execute(
                "SELECT filename, content FROM deposition_files WHERE deposition_id = ? AND id = ?",
                (deposition_id, file_id),
            ).fetchone()
            if row is None:
                raise NotFound("File not found")
            return row["filename"], row["content"]

    def publish(self, deposition_id):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            deposition = self._get(connection, deposition_id)
            if not deposition["files"]:
                raise Conflict("Upload a file before publishing")
            connection.execute(
                "UPDATE depositions SET doi = COALESCE(doi, ?) WHERE id = ?",
                (f"10.5072/fakenodo.{deposition_id}", deposition_id),
            )
            return self._get(connection, deposition_id)

    def delete(self, deposition_id):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if self._get(connection, deposition_id)["submitted"]:
                raise Conflict("Published depositions cannot be deleted")
            connection.execute("DELETE FROM depositions WHERE id = ?", (deposition_id,))
