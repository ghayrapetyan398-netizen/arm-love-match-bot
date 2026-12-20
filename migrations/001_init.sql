-- Dating bot schema
CREATE TABLE IF NOT EXISTS users (
    id            BIGINT PRIMARY KEY,               -- Telegram user id
    username      TEXT,
    lang          TEXT NOT NULL DEFAULT 'ru',
    adult_ok      BOOLEAN NOT NULL DEFAULT FALSE,
    name          TEXT,
    age           SMALLINT CHECK (age IS NULL OR (age BETWEEN 18 AND 99)),
    gender        TEXT CHECK (gender IS NULL OR gender IN ('m','f')),
    looking_for   TEXT CHECK (looking_for IS NULL OR looking_for IN ('m','f','any')),
    city          TEXT,
    city_norm     TEXT,
    bio           TEXT NOT NULL DEFAULT '',
    interests     TEXT[] NOT NULL DEFAULT '{}',
    is_registered BOOLEAN NOT NULL DEFAULT FALSE,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,    -- false = profile paused/hidden
    is_banned     BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS users_search_idx ON users (is_registered, is_active, is_banned, gender);

CREATE TABLE IF NOT EXISTS photos (
    id        BIGSERIAL PRIMARY KEY,
    user_id   BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    file_id   TEXT NOT NULL,
    position  SMALLINT NOT NULL
);
CREATE INDEX IF NOT EXISTS photos_user_idx ON photos (user_id, position);

-- value: 1 like, -1 dislike, 0 skipped ("next")
CREATE TABLE IF NOT EXISTS likes (
    from_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    to_id      BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    value      SMALLINT NOT NULL CHECK (value IN (-1,0,1)),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (from_id, to_id)
);
CREATE INDEX IF NOT EXISTS likes_to_idx ON likes (to_id, value);

CREATE TABLE IF NOT EXISTS matches (
    id         BIGSERIAL PRIMARY KEY,
    user_a     BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    user_b     BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_message_at TIMESTAMPTZ,
    CHECK (user_a < user_b),
    UNIQUE (user_a, user_b)
);
CREATE INDEX IF NOT EXISTS matches_b_idx ON matches (user_b);

CREATE TABLE IF NOT EXISTS messages (
    id         BIGSERIAL PRIMARY KEY,
    match_id   BIGINT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    sender_id  BIGINT NOT NULL,
    text       TEXT NOT NULL,
    delivered  BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_match_idx ON messages (match_id, id);

CREATE TABLE IF NOT EXISTS blocks (
    blocker_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    blocked_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (blocker_id, blocked_id)
);

CREATE TABLE IF NOT EXISTS reports (
    id          BIGSERIAL PRIMARY KEY,
    reporter_id BIGINT NOT NULL,
    reported_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reason      TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (reporter_id, reported_id)
);

CREATE TABLE IF NOT EXISTS shared_contacts (
    match_id   BIGINT NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    user_id    BIGINT NOT NULL,
    username   TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (match_id, user_id)
);

-- persistent aiogram FSM storage (survives restarts)
CREATE TABLE IF NOT EXISTS fsm_storage (
    key   TEXT PRIMARY KEY,
    state TEXT,
    data  JSONB NOT NULL DEFAULT '{}'::jsonb,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS heartbeat (
    id         SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    ts         TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
