CREATE TABLE IF NOT EXISTS submissions (
    id          TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL,
    url         TEXT NOT NULL,
    service     TEXT NOT NULL,
    status      TEXT NOT NULL,
    result_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contact_messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    name       TEXT NOT NULL,
    email      TEXT NOT NULL,
    message    TEXT NOT NULL
);
