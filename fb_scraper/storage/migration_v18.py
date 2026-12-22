"""Đổi tên bảng tại chỗ, giữ nguyên ID, liên kết kết quả cũ và dữ liệu nguồn."""

import sqlite3


def rename_assessments(db):
    # SQLite 3.26+ cập nhật cả REFERENCES khi tắt foreign_keys trong migration.
    if sqlite3.sqlite_version_info < (3, 26, 0):
        raise RuntimeError("Cần SQLite 3.26 trở lên để đổi tên bảng phân tích an toàn.")
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "ai_assessments" in tables:
        if "groq_assessments" in tables:
            raise RuntimeError("Có hai bảng kết quả. Dừng nâng cấp để tránh ghi đè dữ liệu.")
        return
    legacy = db.execute("PRAGMA legacy_alter_table").fetchone()[0]
    try:
        db.execute("PRAGMA legacy_alter_table=OFF")
        db.execute("ALTER TABLE groq_assessments RENAME TO ai_assessments")
        db.execute("DROP INDEX IF EXISTS idx_groq_post")
        db.execute("DROP INDEX IF EXISTS idx_groq_cache")
        db.execute("CREATE INDEX idx_ai_post ON ai_assessments(post_id, id DESC)")
        db.execute("CREATE INDEX idx_ai_cache ON ai_assessments(post_id, cache_key)")
    finally:
        db.execute(f"PRAGMA legacy_alter_table={legacy}")
