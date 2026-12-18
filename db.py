"""SQLite storage. Every query uses parameters, never string formatting."""
import json
import os
import sqlite3
from contextlib import contextmanager

SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")


@contextmanager
def connect(path):
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        with connection:  # commits on success, rolls back on error
            yield connection
    finally:
        connection.close()


def init_db(path):
    """Create the database file and tables. Safe to run repeatedly."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(SCHEMA_PATH, encoding="utf-8") as schema, connect(path) as db:
        db.executescript(schema.read())


def ping(path):
    with connect(path) as db:
        db.execute("SELECT COUNT(*) FROM submissions").fetchone()


def save_submission(path, record):
    with connect(path) as db:
        db.execute(
            "INSERT INTO submissions (id, created_at, url, service, status, result_json) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (record["id"], record["created_at"], record["submitted_url"],
             record["service"], record["status"], json.dumps(record)),
        )


def get_submission(path, submission_id):
    with connect(path) as db:
        row = db.execute("SELECT result_json FROM submissions WHERE id = ?", (submission_id,)).fetchone()
    return json.loads(row["result_json"]) if row else None


def delete_submission(path, submission_id):
    with connect(path) as db:
        return db.execute("DELETE FROM submissions WHERE id = ?", (submission_id,)).rowcount > 0


def save_message(path, created_at, name, email, message):
    with connect(path) as db:
        return db.execute(
            "INSERT INTO contact_messages (created_at, name, email, message) VALUES (?, ?, ?, ?)",
            (created_at, name, email, message),
        ).lastrowid


def list_messages(path, limit=100):
    with connect(path) as db:
        rows = db.execute(
            "SELECT id, created_at, name, email, message FROM contact_messages ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(row) for row in rows]
