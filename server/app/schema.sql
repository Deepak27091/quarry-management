-- TEJA Quarry Manager: database schema (PostgreSQL 14+)
CREATE TABLE IF NOT EXISTS users (
  id            TEXT PRIMARY KEY,            -- u_xxxx, used as createdBy in records
  username      TEXT UNIQUE NOT NULL,
  name          TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  is_owner      BOOLEAN NOT NULL DEFAULT FALSE,
  active        BOOLEAN NOT NULL DEFAULT TRUE,
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- every app record: one row per document, same JSON the frontend uses
CREATE TABLE IF NOT EXISTS docs (
  collection  TEXT NOT NULL,
  id          TEXT NOT NULL,
  quarry_id   TEXT,                           -- NULL for company-wide collections
  data        JSONB NOT NULL,
  version     INTEGER NOT NULL DEFAULT 1,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (collection, id)
);
CREATE INDEX IF NOT EXISTS docs_quarry ON docs (collection, quarry_id);
CREATE INDEX IF NOT EXISTS docs_updated ON docs (updated_at);
-- numbers (blockId / no) must be unique inside a quarry
CREATE UNIQUE INDEX IF NOT EXISTS docs_block_no ON docs (quarry_id, (data->>'blockId')) WHERE collection='blocks';
CREATE UNIQUE INDEX IF NOT EXISTS docs_sale_no  ON docs (quarry_id, (data->>'no'))      WHERE collection='sales';
CREATE UNIQUE INDEX IF NOT EXISTS docs_adj_no   ON docs (quarry_id, (data->>'no'))      WHERE collection='adjustments';

-- photos, licence scans, generated PDFs
CREATE TABLE IF NOT EXISTS files (
  id           TEXT PRIMARY KEY,
  content_type TEXT NOT NULL,
  size         INTEGER NOT NULL,
  bytes        BYTEA NOT NULL,
  created_by   TEXT,
  created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- change feed for live updates and for the audit trail (never deleted)
CREATE TABLE IF NOT EXISTS changes (
  seq        BIGSERIAL PRIMARY KEY,
  collection TEXT NOT NULL,
  id         TEXT NOT NULL,
  op         TEXT NOT NULL,                   -- add | set | update | delete
  by_user    TEXT,
  at         TIMESTAMPTZ NOT NULL DEFAULT now(),
  before     JSONB,
  after      JSONB
);
