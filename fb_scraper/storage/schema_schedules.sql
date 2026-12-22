CREATE TABLE IF NOT EXISTS crawl_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER UNIQUE REFERENCES sources(id) ON DELETE CASCADE,
    keyword_id INTEGER UNIQUE REFERENCES keywords(id) ON DELETE CASCADE,
    interval_minutes INTEGER NOT NULL CHECK(interval_minutes BETWEEN 1 AND 525600),
    options TEXT NOT NULL CHECK(json_valid(options)),
    next_at INTEGER,
    last_at INTEGER,
    last_job TEXT,
    last_error TEXT,
    CHECK((source_id IS NULL) <> (keyword_id IS NULL))
);
CREATE INDEX IF NOT EXISTS scheduled_due ON crawl_schedules(next_at) WHERE next_at IS NOT NULL;
CREATE TRIGGER IF NOT EXISTS pause_source_schedule AFTER UPDATE OF monitor_enabled ON sources
WHEN NEW.monitor_enabled=0
BEGIN
    UPDATE crawl_schedules SET next_at=NULL WHERE source_id=NEW.id;
END;
CREATE TRIGGER IF NOT EXISTS pause_keyword_schedule AFTER UPDATE OF enabled ON keywords
WHEN NEW.enabled=0
BEGIN
    UPDATE crawl_schedules SET next_at=NULL WHERE keyword_id=NEW.id;
END;
