"""Đọc lịch sử, tra cache và lưu kết quả cùng bằng chứng trong một giao dịch."""

import json
import sqlite3
from contextlib import closing

from fb_scraper.storage import ai_reviews
from fb_scraper.storage import database as storage

from . import inputs


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _decode(row):
    result = dict(row)
    for key in ("result", "usage", "config_snapshot", "input_snapshot", "kb_snapshot"):
        result[key] = json.loads(result[key])
    return result


def history(post_id):
    if type(post_id) is not int or post_id < 1:
        raise ValueError("ID bài viết không hợp lệ.")
    with inputs.connect() as db:
        db.row_factory = sqlite3.Row
        version = db.execute("SELECT data_version FROM posts WHERE id=?", (post_id,)).fetchone()
        if version is None:
            raise ValueError("Bài viết không tồn tại.")
        rows = db.execute(
            "SELECT * FROM ai_assessments WHERE post_id=? ORDER BY id DESC LIMIT 20", (post_id,)
        )
        items = [_decode(row) for row in rows]
        ai_reviews.attach(db, items)
        return {"items": items}


def assessment(identity):
    """Đọc đúng một kết quả và quyền duyệt, kể cả ngoài trang danh sách hiện tại."""
    if type(identity) is not int or not 0 < identity < 2**63:
        raise ValueError("Lần phân tích không hợp lệ.")
    with inputs.connect() as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT * FROM ai_assessments WHERE id=?", (identity,)).fetchone()
        if row is None:
            return None
        record = _decode(row)
        ai_reviews.attach(db, [record])
        return record


def list_posts(params):
    query = params.get("q", [""])[0][:200].casefold()
    selected = params.get("ids", [""])[0]
    offset = max(0, int(params.get("offset", ["0"])[0]))
    limit = max(1, min(100, int(params.get("limit", ["50"])[0])))
    with inputs.connect() as db:
        db.create_function("casefold", 1, lambda value: (value or "").casefold())
        db.row_factory = sqlite3.Row
        where, values = "", []
        if selected:
            if not selected.isdigit():
                raise ValueError("ID bài viết không hợp lệ.")
            where, values = "WHERE id=?", [int(selected)]
        elif query:
            where, values = (
                "WHERE instr(casefold(coalesce(content,'')||' '||coalesce(author,'')),?)>0",
                [query],
            )
        total = db.execute("SELECT count(*) FROM posts " + where, values).fetchone()[0]
        rows = db.execute(
            "SELECT id AS post_id,coalesce(nullif(substr(coalesce(content,''),1,160),''),"
            "(SELECT json_extract(m.metadata,'$.original_name') FROM media m WHERE m.post_id=posts.id "
            "AND m.media_type IN ('audio','video') ORDER BY m.id LIMIT 1),'') AS preview FROM posts "
            + where
            + " ORDER BY id DESC LIMIT ? OFFSET ?",
            (*values, limit, offset),
        )
        return {
            "items": [dict(row) for row in rows],
            "total": total,
            "offset": offset,
            "limit": limit,
        }


def cached_result(post_id, cache_key):
    with inputs.connect() as db:
        db.row_factory = sqlite3.Row
        cached = db.execute(
            "SELECT * FROM ai_assessments WHERE post_id=? AND cache_key=? ORDER BY id DESC LIMIT 1",
            (post_id, cache_key),
        ).fetchone()
        if cached:
            record = {**_decode(cached), "cached": True}
            ai_reviews.attach(db, [record])
            return record
    return None


def save(record):
    post_id = record["post_id"]
    with closing(sqlite3.connect(storage.DB_PATH, timeout=30)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("SELECT data_version FROM posts WHERE id=?", (post_id,)).fetchone()
        if version is None:
            raise ValueError("Bài đã bị xóa trong lúc chờ AI. Chưa lưu kết quả.")
        from fb_scraper.media.registry import save_evidence, validate_locations

        validate_locations(db, post_id, record["result"])
        previous = db.execute(
            "SELECT max(id) FROM ai_assessments WHERE post_id=?", (post_id,)
        ).fetchone()[0]
        record["supersedes_id"] = previous
        stale = version[0] != record["data_version"]
        fields = list(record)
        values = [encoded(value) if isinstance(value, dict) else value for value in record.values()]
        cursor = db.execute(
            f"INSERT INTO ai_assessments ({','.join(fields)}) "
            f"VALUES ({','.join('?' for _ in fields)})",
            values,
        )
        record["id"] = cursor.lastrowid
        save_evidence(db, record["id"], record["result"])
        db.execute(
            "INSERT INTO analysis_raw_refs(assessment_id,observation_id) SELECT ?,id FROM raw_observations WHERE post_id=?",
            (record["id"], post_id),
        )
        ai_reviews.attach(db, [record])
    return stale
