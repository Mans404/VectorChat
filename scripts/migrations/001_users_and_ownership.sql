-- Users, plus an owner column on projects, assets and data_chunks.
-- Safe to run more than once (IF NOT EXISTS everywhere).

CREATE TABLE IF NOT EXISTS users (
    user_id SERIAL PRIMARY KEY,
    user_email VARCHAR NOT NULL UNIQUE,
    user_password_hash VARCHAR NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_users_user_email ON users (user_email);

ALTER TABLE projects    ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users (user_id);
ALTER TABLE assets      ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users (user_id);
ALTER TABLE data_chunks ADD COLUMN IF NOT EXISTS user_id INTEGER REFERENCES users (user_id);

CREATE INDEX IF NOT EXISTS ix_projects_user_id ON projects (user_id);
CREATE INDEX IF NOT EXISTS ix_assets_user_id ON assets (user_id);
CREATE INDEX IF NOT EXISTS ix_data_chunks_user_id ON data_chunks (user_id);
