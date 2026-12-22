"""Collection endpoints shared by runs, sources, keywords and history."""

from contextlib import closing

from fb_scraper.analysis import monitor, store
from fb_scraper.storage import crawl_store, subjects
from fb_scraper.storage import database as storage
from fb_scraper.web import data
from fb_scraper.web.collection.sources import (
    RunRequest,
    TrackedRequest,
    build_plan,
    worker_config,
)
from fb_scraper.web.dashboard import assessments
from fb_scraper.web.dashboard.scope import Scope

from . import schedules

ALIASES = {
    "/api/analysis/keywords": "/api/collect/keywords",
    "/api/analysis/sources": "/api/collect/sources",
    "/api/analysis/runs": "/api/collect/runs",
    "/api/analysis/collect": "/api/collect/start",
    "/api/run": "/api/collect/run",
    "/api/stop": "/api/collect/stop",
}


def handle_get(path, params):
    if path == "/api/collect/subjects":
        with data.database() as db:
            posts = ()
            if db is not None:
                query, args = assessments.selected(Scope.parse({"period": ["all"]}))
                posts = db.execute(
                    query + """SELECT p.author,p.author_url,p.url,s.flagged AND s.ai_latest
                               FROM selected s JOIN posts p ON p.id=s.id ORDER BY p.id DESC""",
                    args,
                )
            return subjects.listing(db, params, posts), 200
    path = ALIASES.get(path, path)
    if path == "/api/collect/schedules":
        with data.database() as db:
            return {"items": schedules.listing(db) if db else []}, 200
    if path not in {"/api/collect/keywords", "/api/collect/sources", "/api/collect/runs"}:
        return None
    with data.database() as db:
        if db is None:
            return (
                ({"runs": []}, 200)
                if path.endswith("/runs")
                else ({"error": "Chưa có database. Hãy bắt đầu thu thập hoặc nhập dữ liệu."}, 404)
            )
        if path.endswith("/runs"):
            return {"runs": crawl_store.list_runs(db, int(params.get("limit", ["50"])[0]))}, 200
        if path.endswith("/sources"):
            return {"sources": monitor.list_sources(db)}, 200
        return {
            "keywords": store.list_keywords(db),
            "performance": store.keyword_performance(db),
        }, 200


def handle_post(path, payload, manager):
    if path == "/api/collect/subjects":
        if not isinstance(payload, dict):
            raise ValueError("Dữ liệu đối tượng không hợp lệ.")
        with closing(storage.init_db()) as db:
            return subjects.change(db, payload), 200
    path = ALIASES.get(path, path)
    if path == "/api/collect/schedules":
        with closing(storage.init_db()) as db:
            return schedules.change(db, payload), 200
    if path not in {
        "/api/collect/run",
        "/api/collect/stop",
        "/api/collect/start",
        "/api/collect/keywords",
        "/api/collect/sources",
    }:
        return None
    if not isinstance(payload, dict):
        raise ValueError("Dữ liệu phải là object JSON.")
    if path.endswith("/stop"):
        return {"stopping": manager.stop()}, 200
    if path.endswith("/run"):
        request = RunRequest.model_validate(payload)
        return {"job_id": manager.start(worker_config(request, build_plan(request)))}, 202
    if path.endswith("/start"):
        request = TrackedRequest.model_validate(payload)
        with closing(storage.init_db()) as db:
            plan = (
                monitor.keyword_plan(db, request.category or None)
                if request.target == "keywords"
                else monitor.due_plan(db, request.interval_hours)
            )
        if not plan:
            raise ValueError("Không có từ khóa hoặc nguồn theo dõi đang bật.")
        return {"job_id": manager.start(worker_config(request, plan)), "sources": len(plan)}, 202
    with closing(storage.init_db()) as db:
        if path.endswith("/sources"):
            if payload.get("action") == "add":
                return {
                    "id": monitor.add_source(
                        db, payload.get("url", ""), payload.get("kind", "auto")
                    )
                }, 200
            monitor.set_monitored(db, int(payload["id"]), bool(payload.get("enabled")))
            return {"ok": True}, 200
        action = payload.get("action")
        if action == "add":
            identity, created = store.add_keyword(
                db, payload.get("keyword", ""), payload.get("category", "OTHER")
            )
            return {"id": identity, "created": created}, 200
        if action == "remove":
            return {"removed": store.remove_keyword(db, payload["id"])}, 200
        if action == "toggle":
            return {
                "updated": store.set_keyword_enabled(
                    db, int(payload["id"]), bool(payload.get("enabled"))
                )
            }, 200
        raise ValueError("Thao tác từ khóa không hợp lệ.")
