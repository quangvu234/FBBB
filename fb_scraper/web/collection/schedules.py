"""Persistent per-target schedules. The web server owns the timer and the worker."""

import sqlite3
import threading
import time
from contextlib import closing
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from fb_scraper.common.logs import get_logger
from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import as_dict

from .sources import RunRequest, TrackedOptions, build_plan, worker_config

log = get_logger(__name__)
AVAILABLE = "(s.monitor_enabled=1 OR k.enabled=1)"
JOIN = """FROM crawl_schedules c
          LEFT JOIN sources s ON s.id=c.source_id
          LEFT JOIN keywords k ON k.id=c.keyword_id"""


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["save"]
    target: Literal["monitored", "keywords"]
    target_id: int = Field(gt=0, le=2**63 - 1)
    interval_minutes: int = Field(ge=1, le=525600)
    options: TrackedOptions


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["pause", "resume", "delete"]
    id: int = Field(gt=0, le=2**63 - 1)


def _saved_options(raw):
    # Lịch cũ có thể lưu tùy chọn đã bỏ. Yêu cầu mới vẫn kiểm tra nghiêm ngặt.
    options = TrackedOptions.model_validate_json(raw, extra="ignore")
    # Không tự giảm số khung của lịch đã lưu trước khi có chế độ Cân bằng.
    if options.video_frame_ocr and "video_ocr_mode" not in options.model_fields_set:
        options.video_ocr_mode = "detailed"
    return options


def listing(db):
    cursor = db.execute(f"""SELECT c.id, c.source_id, c.keyword_id, c.interval_minutes, c.next_at,
        c.last_at, c.last_error, c.options, coalesce(k.keyword,s.source_label) AS label,
        coalesce({AVAILABLE},0) AS available, r.status AS last_status, r.id AS run_id
        {JOIN} LEFT JOIN crawl_runs r ON r.job_id=c.last_job
        ORDER BY c.next_at IS NULL,c.next_at,c.id""")
    result = []
    for row in cursor:
        item = as_dict(cursor, row)
        item["options"] = _saved_options(item["options"]).model_dump()
        result.append(item)
    return result


def target_plan(db, source_id, keyword_id):
    if keyword_id is not None:
        row = db.execute(
            "SELECT keyword FROM keywords WHERE id=? AND enabled=1", (keyword_id,)
        ).fetchone()
        if row:
            return [dict(kind="keyword", mode="keyword", value=row[0])]
    else:
        row = db.execute(
            """SELECT source_type,source_ref FROM sources WHERE id=? AND monitor_enabled=1
                            AND source_type IN ('page','group','profile')""",
            (source_id,),
        ).fetchone()
        if row:
            return build_plan(RunRequest(sources=row[1], mode=row[0]))
    raise ValueError("Hãy bật theo dõi nguồn hoặc từ khóa này trước khi đặt lịch.")


def change(db, payload):
    now = int(time.time())
    with db:
        db.execute("BEGIN IMMEDIATE")
        if isinstance(payload, dict) and payload.get("action") == "save":
            spec = Schedule.model_validate(payload)
            source, keyword = (
                (spec.target_id, None) if spec.target == "monitored" else (None, spec.target_id)
            )
            plan = target_plan(db, source, keyword)
            worker_config(spec.options, plan)
            delay = spec.interval_minutes
            # A target has exactly one schedule. Saving it again replaces its settings.
            db.execute(
                """INSERT INTO crawl_schedules(source_id,keyword_id,interval_minutes,options,next_at)
                VALUES(?,?,?,?,?) ON CONFLICT DO UPDATE SET interval_minutes=excluded.interval_minutes,
                options=excluded.options,next_at=excluded.next_at,last_error=NULL""",
                (source, keyword, delay, spec.options.model_dump_json(), now + delay * 60),
            )
        else:
            cmd = Command.model_validate(payload)
            row = db.execute(
                "SELECT source_id,keyword_id,interval_minutes,options FROM crawl_schedules WHERE id=?",
                (cmd.id,),
            ).fetchone()
            if not row:
                raise ValueError("Lịch này không còn tồn tại.")
            if cmd.action == "delete":
                db.execute("DELETE FROM crawl_schedules WHERE id=?", (cmd.id,))
            elif cmd.action == "pause":
                db.execute("UPDATE crawl_schedules SET next_at=NULL WHERE id=?", (cmd.id,))
            else:
                worker_config(_saved_options(row[3]), target_plan(db, *row[:2]))
                db.execute(
                    "UPDATE crawl_schedules SET next_at=?,last_error=NULL WHERE id=?",
                    (now + row[2] * 60, cmd.id),
                )
    return {"ok": True}


def dispatch(manager):
    """Start at most one due job. Coalesce missed periods and leave busy jobs due."""
    current = manager.snapshot()["current"]
    if current and current["status"] in ("running", "stopping"):
        return
    now = int(time.time())
    with (
        closing(
            sqlite3.connect(storage.DB_PATH.resolve().as_uri() + "?mode=rw", uri=True, timeout=2)
        ) as db,
        db,
    ):
        db.execute("PRAGMA foreign_keys=ON")
        if not db.execute(
            "SELECT 1 FROM crawl_schedules WHERE next_at<=? LIMIT 1", (now,)
        ).fetchone():
            return
        # Serialize selection with pause/delete and other local server instances.
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            f"""SELECT c.id,c.source_id,c.keyword_id,c.interval_minutes,c.options
            {JOIN} WHERE c.next_at<=? AND {AVAILABLE} ORDER BY c.next_at,c.id LIMIT 1""",
            (now,),
        ).fetchone()
        if not row:
            return
        identity, source, keyword, minutes, options = row
        try:
            plan = target_plan(db, source, keyword)
            config = worker_config(_saved_options(options), plan)
            job = manager.start({**config, "schedule_id": identity})
        except RuntimeError:
            # Let other schedules proceed while a manual crawl or an AI batch holds its slot.
            db.execute(
                "UPDATE crawl_schedules SET next_at=?,last_error=? WHERE id=?",
                (now + 10, "Tác vụ đang bận. Lịch sẽ tự thử lại.", identity),
            )
            return
        except Exception as error:
            log.warning("Không thể khởi chạy lịch %s (%s)", identity, type(error).__name__)
            message = (
                str(error)[:250]
                if isinstance(error, ValueError)
                else "Không thể mở tác vụ. Kiểm tra cấu hình."
            )
            db.execute(
                "UPDATE crawl_schedules SET next_at=?,last_error=? WHERE id=?",
                (now + minutes * 60, message, identity),
            )
            return
        db.execute(
            "UPDATE crawl_schedules SET next_at=?,last_at=?,last_job=?,last_error=NULL WHERE id=?",
            (now + minutes * 60, now, job, identity),
        )


class Scheduler:
    def __init__(self, manager):
        self.manager = manager
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._loop, name="crawl-scheduler", daemon=True)

    def start(self):
        self.thread.start()

    def _loop(self):
        while not self.stop.is_set():
            try:
                dispatch(self.manager)
            except Exception:
                log.exception("Chưa kiểm tra được lịch thu thập.")
            self.stop.wait(10)

    def close(self):
        self.stop.set()
        self.thread.join()
