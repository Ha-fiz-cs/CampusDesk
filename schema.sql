CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    name TEXT NOT NULL,
    department TEXT,
    role TEXT NOT NULL CHECK (role IN ('student', 'principal'))
);

CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES users (id),
    certificate_type TEXT NOT NULL CHECK (certificate_type IN ('course', 'bona_fide')),
    purpose TEXT NOT NULL,
    letter TEXT NOT NULL,
    submitted_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'awaiting_review'
        CHECK (status IN ('awaiting_review', 'meeting_requested', 'approved', 'certificate_ready', 'declined')),
    meeting_purpose TEXT,
    meeting_date TEXT,
    meeting_time TEXT,
    meeting_location TEXT,
    CHECK (status <> 'meeting_requested' OR (
        meeting_purpose IS NOT NULL AND meeting_date IS NOT NULL
        AND meeting_time IS NOT NULL AND meeting_location IS NOT NULL
    ))
);

CREATE TABLE IF NOT EXISTS attachments (
    request_id INTEGER PRIMARY KEY REFERENCES requests (id),
    filename TEXT NOT NULL,
    media_type TEXT NOT NULL,
    content BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS certificates (
    request_id INTEGER PRIMARY KEY REFERENCES requests (id),
    issued_at TEXT NOT NULL,
    content BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS request_events (
    id INTEGER PRIMARY KEY,
    request_id INTEGER NOT NULL REFERENCES requests (id),
    actor_id INTEGER NOT NULL REFERENCES users (id),
    title TEXT NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS requests_by_student ON requests (student_id, id DESC);
CREATE INDEX IF NOT EXISTS events_by_request ON request_events (request_id, id DESC);
