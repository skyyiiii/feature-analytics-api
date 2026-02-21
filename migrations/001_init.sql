-- Enable WAL mode for better read concurrency
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA cache_size=-64000;  -- 64MB cache
PRAGMA temp_store=MEMORY;

-- Raw events table
-- Note: user_id_hash is SHA-256 of user_id for PII protection
-- All timestamps are UTC ISO 8601 format
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,           -- Event timestamp (from client)
    received_at TEXT NOT NULL,         -- Server ingest timestamp (for latency analysis)
    user_id_hash TEXT NOT NULL,
    feature TEXT NOT NULL,
    plan TEXT,                         -- Extracted from metadata for fast filtering
    device TEXT,                       -- Extracted from metadata for fast filtering
    metadata_json TEXT NOT NULL,       -- Full metadata as JSON
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Indexes for common query patterns (SQLite requires separate statements)
CREATE INDEX IF NOT EXISTS idx_events_timestamp ON events(timestamp);
CREATE INDEX IF NOT EXISTS idx_events_user_id_hash ON events(user_id_hash);
CREATE INDEX IF NOT EXISTS idx_events_feature ON events(feature);
CREATE INDEX IF NOT EXISTS idx_events_created_at ON events(created_at);
CREATE INDEX IF NOT EXISTS idx_events_plan ON events(plan) WHERE plan IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_events_device ON events(device) WHERE device IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_events_composite ON events(timestamp, feature);

-- Hourly aggregates table (optional, for pre-computed stats)
CREATE TABLE IF NOT EXISTS hourly_aggregates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hour_bucket TEXT NOT NULL,
    feature TEXT NOT NULL,
    event_count INTEGER NOT NULL DEFAULT 0,
    unique_user_hashes TEXT,  -- JSON array for deduplication
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_hourly_unique ON hourly_aggregates(hour_bucket, feature);
CREATE INDEX IF NOT EXISTS idx_hourly_bucket ON hourly_aggregates(hour_bucket);
CREATE INDEX IF NOT EXISTS idx_hourly_feature ON hourly_aggregates(feature);
