-- Per-user project access, and the admin flag on users.
-- Add column and create table only: nothing is dropped, no existing row is rewritten.
-- Safe to run more than once.

ALTER TABLE users ADD COLUMN IF NOT EXISTS is_admin BOOLEAN NOT NULL DEFAULT false;

CREATE TABLE IF NOT EXISTS user_projects (
    user_project_id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    project_id INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_user_projects_user_project UNIQUE (user_id, project_id)
);

CREATE INDEX IF NOT EXISTS ix_user_projects_user_id ON user_projects (user_id);
CREATE INDEX IF NOT EXISTS ix_user_projects_project_id ON user_projects (project_id);
