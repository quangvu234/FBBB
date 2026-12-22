"""A bounded, read-only view of local work. Never expose payloads, logs or API secrets."""

import threading
import time
from collections import deque

from fb_scraper.analysis.ai import batch
from fb_scraper.common.progress import observe
from fb_scraper.storage.schema import now
from fb_scraper.web import data
from fb_scraper.web.collection.schedules import AVAILABLE, JOIN

REQUESTS = {
    "/api/analysis/ai/analyze": "single",
    "/api/av/analyze": "vision",
    "/api/analysis/import": "import",
    "/api/analysis/ai/test": "connection",
}


class Activity:
    def __init__(self):
        self.lock = threading.Lock()
        self.current = {}
        self.recent = deque(maxlen=5)

    def perform(self, path, payload, operation):
        kind = REQUESTS.get(path)
        if not kind:
            return operation()
        item = dict(kind=kind, status="running", started_at=now(), stage="preparing")
        key = "media_id" if kind == "vision" else "post_id"
        identity = payload.get(key) if isinstance(payload, dict) else None
        if type(identity) is int and identity > 0:
            item[key] = identity

        def update(stage, model):
            with self.lock:
                item.update(stage=stage, model=model)

        with self.lock:
            self.current[id(item)] = item
        status = "failed"
        try:
            with observe(update):
                result, code = operation()
            if code < 400:
                status = "completed"
            return result, code
        finally:
            with self.lock:
                self.current.pop(id(item))
                if kind != "connection":
                    self.recent.appendleft(dict(item, status=status, finished_at=now(), stage=None))

    def snapshot(self, manager):
        with self.lock:
            items = [dict(row) for row in self.current.values()]
            recent = list(self.recent)
        jobs = manager.snapshot()
        job = jobs.get("current")
        recent.extend(_collection(previous) for previous in jobs.get("history", [])[1:6])
        media_run = None
        if job:
            record = _collection(job)
            if job["status"] in ("running", "stopping"):
                items.append(record)
                if record["kind"] == "crawl_video":
                    media_run = (job.get("video_text") or {}).get("current_run_id")
            else:
                recent.append(record)
        try:
            queue = batch.QUEUE.progress()
        except (OSError, ValueError):
            queue = {"status": "unavailable"}
        if queue and queue["status"] != "idle":
            row = _batch(queue)
            (
                recent
                if row["status"] in ("completed", "partial", "failed", "cancelled")
                else items
            ).append(row)
        upcoming = None
        with data.database() as db:
            if db:
                _media(db, items, media_run)
                for media, status, finished in db.execute("""
                        SELECT media_id,status,finished_at FROM media_processing_runs
                        WHERE finished_at IS NOT NULL ORDER BY id DESC LIMIT 5"""):
                    recent.append(
                        dict(kind="media", media_id=media, status=status, finished_at=finished)
                    )
                schedule = db.execute(f"""SELECT c.next_at,c.source_id {JOIN}
                    WHERE c.next_at IS NOT NULL AND {AVAILABLE}
                    ORDER BY c.next_at,c.id LIMIT 1""").fetchone()
                if schedule:
                    upcoming = {"at": schedule[0], "type": "sources" if schedule[1] else "keywords"}
        recent.sort(key=lambda row: row.get("finished_at") or "", reverse=True)
        return {
            "items": items,
            "recent": recent[:5],
            "upcoming": upcoming,
            "timestamp": time.time(),
        }


def _collection(job):
    row = {key: job.get(key) for key in ("status", "started_at", "finished_at", "schedule_id")}
    row["kind"] = "browser" if job.get("action") == "browser" else "crawl"
    phase = job.get("phase")
    row["stage"] = phase
    if phase == "analysis":
        report = job.get("analysis") or {}
        row.update(
            kind="crawl_analysis",
            stage=report.get("live_stage"),
            post_id=report.get("current_post_id"),
            model=report.get("active_model") or report.get("model"),
            processed=report.get("processed"),
            total=report.get("total"),
            failed=report.get("failed"),
            retry_at=report.get("next_retry_at"),
        )
        if row["status"] == "running" and row["retry_at"]:
            row["status"] = "waiting"
        if report.get("status") == "paused" and row["status"] != "stopping":
            row["status"] = "paused"
    elif phase == "media":
        report = job.get("video_text") or {}
        row.update(
            kind="crawl_video",
            processed=report.get("completed", 0) + report.get("failed", 0),
            total=report.get("total"),
            failed=report.get("failed"),
        )
    elif row["kind"] == "crawl":
        row.update(
            processed=job.get("completed", 0),
            total=job.get("total"),
            stage=job.get("collect_stage"),
        )
    return row


def _batch(queue):
    row = {
        k: queue.get(k)
        for k in (
            "status",
            "processed",
            "total",
            "failed",
            "started_at",
            "finished_at",
            "stage",
            "model",
            "run_id",
            "pause_reason_code",
        )
    }
    row.update(
        kind="batch", post_id=queue.get("current_post_id"), retry_at=queue.get("next_retry_at")
    )
    if row["status"] == "paused" and queue.get("circuit_retry_at"):
        row["retry_at"] = queue["circuit_retry_at"] / 1000
    if row["status"] == "completed" and row["failed"]:
        row["status"] = "partial"
    if row["status"] == "waiting":
        row["stage"] = "quota"
    elif row["status"] == "running" and row["retry_at"]:
        row.update(status="waiting", stage="interval")
    return row


def _media(db, items, media_run):
    queued = 0
    for identity, media, status, stage, progress, started, stop in db.execute("""
            SELECT id,media_id,status,stage,progress,started_at,cancel_requested
            FROM media_processing_runs WHERE status IN ('queued','running')"""):
        if identity == media_run:
            row = next(item for item in items if item["kind"] == "crawl_video")
            row.update(media_id=media, media_progress=round(progress * 100), stage=stage)
        elif status == "queued":
            queued += 1
        else:
            items.append(
                dict(
                    kind="media",
                    media_id=media,
                    status="stopping" if stop else status,
                    stage=stage,
                    started_at=started,
                    processed=round(progress * 100),
                    total=100,
                )
            )
    if queued:
        items.append(dict(kind="media", status="queued", total=queued))
