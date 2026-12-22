"""API phân tích và quản lý đầu vào thu thập; không có chấm điểm bằng luật."""

import base64
import binascii
import csv
import io
import re
from contextlib import contextmanager
from pathlib import Path

from fb_scraper.analysis import importer
from fb_scraper.storage import database as storage
from fb_scraper.storage.files import csv_value
from fb_scraper.web import data
from fb_scraper.web.api import ai as ai_api
from fb_scraper.web.api import research as research_api
from fb_scraper.web.collection import api as collection_api
from fb_scraper.web.dashboard.service import dashboard

MAX_UPLOAD = 20 * 1024 * 1024
RETIRED = {
    "review",
    "labels",
    "rules",
    "settings",
    "check",
    "run",
    "expand",
    "suggestions",
    "actors",
    "entities",
    "kb",
}


def retired(path):
    return path.removeprefix("/api/analysis/").split("/")[0] in RETIRED


@contextmanager
def writable():
    db = storage.init_db()
    try:
        yield db
    finally:
        db.close()


def _rows(db, query, values=()):
    cursor = db.execute(query, values)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor]


def handle_get(path, params):
    collection = collection_api.handle_get(path, params)
    if collection is not None:
        return collection
    if retired(path):
        return ({"error": "Chức năng cũ đã được gỡ; hệ thống chỉ phân tích."}, 404)
    if path.startswith(ai_api.PREFIX):
        return ai_api.handle_get(path, params)
    if path == "/api/analysis/contents":
        from fb_scraper.web.work_queues import contents

        return contents(params), 200
    if path == "/api/analysis/review-queue":
        from fb_scraper.web.work_queues import listing

        return listing(params), 200
    if path == "/api/analysis/overview":
        return (dashboard({"period": ["all"]}), 200)
    if path == "/api/analysis/posts":
        return (
            data.list_posts(
                params.get("q", [""])[0],
                max(0, int(params.get("offset", ["0"])[0])),
                max(1, min(100, int(params.get("limit", ["20"])[0]))),
                level=params.get("level", [""])[0],
                source=params.get("source", [""])[0],
                scope=params,
            ),
            200,
        )
    if path.startswith("/api/analysis/posts/"):
        identity = int(path.rsplit("/", 1)[-1])
        with data.database() as db:
            key = (
                db.execute("SELECT post_key FROM posts WHERE id=?", (identity,)).fetchone()
                if db
                else None
            )
        item = data.get_post(key[0]) if key else None
        return (item, 200) if item else ({"error": "Không tìm thấy bài viết."}, 404)
    with data.database() as db:
        if db is None:
            return ({"error": "Chưa có database. Hãy bắt đầu thu thập hoặc nhập dữ liệu."}, 404)
        from fb_scraper.web.api import foundation

        found = foundation.get(db, path, params)
        if found is not None:
            return found, 200
        research = research_api.get(db, path, params)
        if research is not None:
            return (research, 200)
        if path == "/api/analysis/imports":
            return (
                {"batches": _rows(db, "SELECT * FROM import_batches ORDER BY id DESC LIMIT 20")},
                200,
            )
        if path == "/api/analysis/export":
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(
                [
                    "post_id",
                    "post_key",
                    "author",
                    "ai_label",
                    "model",
                    "created_at",
                    "stale",
                    "reason",
                    "alert_decision",
                    "priority",
                    "analysis_version",
                ]
            )
            query = """SELECT p.id,p.post_key,p.author,json_extract(a.result,'$.suggested_label'),a.model,a.created_at,
                a.data_version!=p.data_version,json_extract(a.result,'$.reason'),json_extract(a.result,'$.alert.decision'),
                json_extract(a.result,'$.alert.priority'),json_extract(a.result,'$.analysis_version') FROM posts p
                JOIN ai_assessments a ON a.id=(SELECT max(x.id) FROM ai_assessments x WHERE x.post_id=p.id)
                WHERE json_valid(a.result) ORDER BY p.id"""
            writer.writerows(([csv_value(value) for value in row] for row in db.execute(query)))
            return (("\ufeff" + output.getvalue()).encode("utf-8"), "text/csv")
    return ({"error": "Không tìm thấy đường dẫn."}, 404)


def _save_upload(payload):
    name = Path(str(payload.get("file_name", "dataset"))).name
    name = re.sub("[^\\w.\\-]+", "_", name)[:100] or "dataset"
    try:
        content = base64.b64decode(payload.get("data_base64", ""), validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("Tệp tải lên không hợp lệ.") from None
    if not content or len(content) > MAX_UPLOAD:
        raise ValueError("Tệp rỗng hoặc lớn hơn 20 MB.")
    folder = storage.DATA / "imports"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    target.write_bytes(content)
    return target


def handle_post(path, payload, manager):
    if retired(path):
        return ({"error": "Chức năng cũ đã được gỡ; hệ thống chỉ phân tích."}, 404)
    if path.startswith(ai_api.PREFIX):
        return ai_api.handle_post(path, payload, manager)
    collection = collection_api.handle_post(path, payload, manager)
    if collection is not None:
        return collection
    with writable() as db:
        if path == "/api/analysis/import":
            target = _save_upload(payload)
            result = importer.import_file(
                db,
                target,
                file_format=payload.get("format") or None,
                table=payload.get("table") or None,
                dataset=payload.get("dataset") or None,
            )
            storage.export_jsonl(db)
            return (result, 200)
    return ({"error": "Không tìm thấy thao tác."}, 404)
