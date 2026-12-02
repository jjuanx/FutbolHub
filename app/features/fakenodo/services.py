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
                    concept_id INTEGER,
                    parent_id INTEGER,
                    editing INTEGER NOT NULL DEFAULT 0,
                    pending_metadata TEXT,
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
            # Upgrade stores created by #27 without losing their files or DOIs.
            connection.execute("BEGIN IMMEDIATE")
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(depositions)")}
            for name, definition in {
                "concept_id": "INTEGER",
                "parent_id": "INTEGER",
                "editing": "INTEGER NOT NULL DEFAULT 0",
                "pending_metadata": "TEXT",
            }.items():
                if name not in columns:
                    connection.execute(f"ALTER TABLE depositions ADD COLUMN {name} {definition}")
            connection.execute("UPDATE depositions SET concept_id = id WHERE concept_id IS NULL")
            connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS one_draft_per_concept "
                "ON depositions(concept_id) WHERE doi IS NULL"
            )
            connection.commit()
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
        latest = connection.execute(
            "SELECT id FROM depositions WHERE concept_id = ? ORDER BY id DESC LIMIT 1", (row["concept_id"],)
        ).fetchone()
        return {
            "id": row["id"],
            "metadata": json.loads(row["pending_metadata"] or row["metadata"]),
            "doi": row["doi"],
            "conceptrecid": str(row["concept_id"]),
            "conceptdoi": f"10.5072/fakenodo.concept.{row['concept_id']}",
            "latest_draft_id": latest["id"],
            "submitted": row["doi"] is not None,
            "state": "done" if row["doi"] and not row["editing"] else "unsubmitted",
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
            connection.execute("UPDATE depositions SET concept_id = id WHERE id = ?", (cursor.lastrowid,))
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
            row = connection.execute("SELECT parent_id, doi FROM depositions WHERE id = ?", (deposition_id,)).fetchone()
            if row["parent_id"] is not None and row["doi"] is None:

                def snapshot(identifier):
                    return [
                        tuple(file)
                        for file in connection.execute(
                            "SELECT filename, content FROM deposition_files WHERE deposition_id = ? ORDER BY filename",
                            (identifier,),
                        )
                    ]

                if snapshot(deposition_id) == snapshot(row["parent_id"]):
                    raise Conflict("Change the files for a new version; edit metadata on the existing record instead")
            connection.execute(
                "UPDATE depositions SET doi = COALESCE(doi, ?), "
                "metadata = COALESCE(pending_metadata, metadata), pending_metadata = NULL, editing = 0 WHERE id = ?",
                (f"10.5072/fakenodo.{deposition_id}", deposition_id),
            )
            return self._get(connection, deposition_id)

    def delete(self, deposition_id):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if self._get(connection, deposition_id)["submitted"]:
                raise Conflict("Published depositions cannot be deleted")
            connection.execute("DELETE FROM depositions WHERE id = ?", (deposition_id,))

    def edit(self, deposition_id):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if not self._get(connection, deposition_id)["submitted"]:
                raise Conflict("Draft metadata can be updated directly")
            connection.execute("UPDATE depositions SET editing = 1 WHERE id = ?", (deposition_id,))
            return self._get(connection, deposition_id)

    def update_metadata(self, deposition_id, metadata):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            deposition = self._get(connection, deposition_id)
            if deposition["submitted"]:
                row = connection.execute("SELECT editing FROM depositions WHERE id = ?", (deposition_id,)).fetchone()
                if not row["editing"]:
                    raise Conflict("Unlock published metadata with actions/edit first")
                connection.execute(
                    "UPDATE depositions SET pending_metadata = ? WHERE id = ?", (json.dumps(metadata), deposition_id)
                )
            else:
                connection.execute(
                    "UPDATE depositions SET metadata = ? WHERE id = ?", (json.dumps(metadata), deposition_id)
                )
            return self._get(connection, deposition_id)

    def discard(self, deposition_id):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            deposition = self._get(connection, deposition_id)
            if not deposition["submitted"] or deposition["state"] != "unsubmitted":
                raise Conflict("No published metadata edit to discard")
            connection.execute(
                "UPDATE depositions SET pending_metadata = NULL, editing = 0 WHERE id = ?", (deposition_id,)
            )
            return self._get(connection, deposition_id)

    def new_version(self, deposition_id):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            deposition = self._get(connection, deposition_id)
            if not deposition["submitted"] or deposition["state"] != "done":
                raise Conflict("Publish or finish editing before creating a version")
            concept_id = int(deposition["conceptrecid"])
            latest = connection.execute(
                "SELECT id FROM depositions WHERE concept_id = ? AND doi IS NOT NULL ORDER BY id DESC LIMIT 1",
                (concept_id,),
            ).fetchone()
            if latest["id"] != deposition_id:
                raise Conflict("Create a version from the latest published record")
            draft = connection.execute(
                "SELECT id FROM depositions WHERE concept_id = ? AND doi IS NULL", (concept_id,)
            ).fetchone()
            if draft is None:
                cursor = connection.execute(
                    "INSERT INTO depositions(metadata, concept_id, parent_id) VALUES (?, ?, ?)",
                    (json.dumps(deposition["metadata"]), concept_id, deposition_id),
                )
                connection.execute(
                    "INSERT INTO deposition_files(deposition_id, filename, content) "
                    "SELECT ?, filename, content FROM deposition_files WHERE deposition_id = ?",
                    (cursor.lastrowid, deposition_id),
                )
            return self._get(connection, deposition_id)

    def delete_file(self, deposition_id, file_id):
        with self.connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if self._get(connection, deposition_id)["submitted"]:
                raise Conflict("Published files cannot be removed")
            cursor = connection.execute(
                "DELETE FROM deposition_files WHERE deposition_id = ? AND id = ?", (deposition_id, file_id)
            )
            if cursor.rowcount != 1:
                raise NotFound("File not found")
