CREATE TABLE IF NOT EXISTS backups (
    id         BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    filename   TEXT NOT NULL,
    size_bytes BIGINT NOT NULL,
    method     TEXT NOT NULL,
    tg_file_id TEXT,
    ok         BOOLEAN NOT NULL DEFAULT TRUE,
    error      TEXT
);
