"""Phân tích đúng các bài thuộc lượt thu thập, không chạy lại toàn database."""

import asyncio
import json
import time

from fb_scraper.analysis.ai import batch, client, config, service
from fb_scraper.common.progress import observe

INTERVAL = 15
PAUSE_CODES = {
    "authentication",
    "model_access",
    "rate_limit",
    "connection",
    "timeout",
    "upstream_unavailable",
    "daily_cap",
    "circuit_open",
    "capability",
    "configuration_changed",
}


def validate_start(mode):
    if mode in {None, "none"}:
        return None
    if mode != "ai":
        raise ValueError("Chế độ phân tích không hợp lệ.")
    settings = config.load()
    if not settings["api_key"]:
        raise ValueError("Chưa có API key. Mở Cấu hình API để cấu hình gateway trước.")
    if batch.QUEUE.active():
        raise RuntimeError("Hàng đợi AI đang chạy. Hãy tạm dừng trước khi thu thập kèm phân tích.")
    return {key: settings[key] for key in ("profile_id", "profile_revision", "model")}


def acquire(mode):
    connection = validate_start(mode)
    if not connection:
        return None
    if not service.LOCK.acquire(blocking=False):
        raise RuntimeError(
            "AI đang xử lý yêu cầu khác. Hãy chờ trước khi bắt đầu lượt thu thập kèm AI."
        )
    return connection


def release(leased):
    if leased:
        service.LOCK.release()


def crawl_ai_running(manager):
    current = manager.snapshot().get("current") if manager else None
    return bool(
        current
        and current.get("analysis_mode") == "ai"
        and current["status"] in {"running", "stopping"}
    )


def _save(db, run, report, emit, mode):
    saved = {
        key: value
        for key, value in report.items()
        if key != "pending_post_ids" or report["status"] != "running"
    }
    run.config["analysis"] = saved
    with db:
        db.execute(
            "UPDATE crawl_runs SET config=? WHERE id=?",
            (json.dumps(run.config, ensure_ascii=False), run.id),
        )
    emit(
        type="analysis",
        phase="analysis",
        analysis_mode=mode,
        analysis={key: value for key, value in saved.items() if key != "pending_post_ids"},
        label=f"Phân tích: {report['processed']}/{report['total']} bài · {report['failed']} lỗi",
    )


async def _infer(post_id, connection):
    """Chờ yêu cầu đã gửi trước khi dừng."""
    payload = {"post_id": post_id, "automatic": True, **connection}
    pending = asyncio.create_task(asyncio.to_thread(service.analyze, payload))
    stopped = False
    try:
        try:
            result = await asyncio.shield(pending)
        except asyncio.CancelledError:
            stopped = True
            result = await pending
        return result, None, stopped
    except (client.AIError, ValueError) as error:
        return None, error, stopped


async def analyze(db, run, mode, emit, *, connection=None):
    if mode in {None, "none"}:
        return
    if mode != "ai":
        raise ValueError("Chế độ phân tích không hợp lệ.")
    identities = [
        row[0]
        for row in db.execute(
            "SELECT DISTINCT post_id FROM post_hits WHERE run_id=? ORDER BY post_id", (run.id,)
        )
    ]
    if not identities:
        return
    report = {
        "mode": mode,
        "status": "running",
        "total": len(identities),
        "processed": 0,
        "succeeded": 0,
        "cached": 0,
        "skipped": 0,
        "failed": 0,
        "tokens": 0,
        "pending_post_ids": identities[:],
    }
    _save(db, run, report, emit, mode)
    try:
        settings = service.default_connection(connection)
        connection = {key: settings[key] for key in ("profile_id", "profile_revision")}
        report.update(
            model=settings["model"],
            profile_id=settings["profile_id"],
            profile_name=settings["profile_name"],
        )

        def show_step(stage, active_model=None, **fields):
            live = {key: value for key, value in report.items() if key != "pending_post_ids"}
            live.update(live_stage=stage, active_model=active_model, **fields)
            emit(type="analysis", phase="analysis", analysis_mode=mode, analysis=live)

        for index, identity in enumerate(identities):

            def current(stage, active_model=None):
                show_step(stage, active_model, current_post_id=identity)

            current("preparing")
            with observe(current):
                result, error, stopped = await _infer(identity, connection)
            if error:
                run.error(f"analysis:post:{identity}", error)
                if getattr(error, "code", "") in PAUSE_CODES:
                    report.update(status="paused", message=str(error))
                    if stopped:
                        raise asyncio.CancelledError()
                    break
                report["failed"] += 1
            else:
                report[
                    "skipped"
                    if result.get("skipped")
                    else "cached"
                    if result["cached"]
                    else "succeeded"
                ] += 1
                report["tokens"] += (
                    0 if result["cached"] else result["usage"].get("total_tokens", 0)
                )
            report["processed"] += 1
            report["pending_post_ids"] = identities[index + 1 :]
            _save(db, run, report, emit, mode)
            if stopped:
                raise asyncio.CancelledError()
            if index + 1 < len(identities) and (error or not result["cached"]):
                show_step("interval", next_retry_at=time.time() + INTERVAL)
                await asyncio.sleep(INTERVAL)
        if report["status"] == "running":
            report["status"] = "partial" if report["failed"] else "completed"
    except asyncio.CancelledError:
        report["status"] = "cancelled"
        raise
    except client.AIError as error:
        report.update(
            status="paused" if error.code in PAUSE_CODES else "partial", message=str(error)
        )
        run.error("analysis", error)
    except Exception as error:
        message = f"Phân tích lỗi cục bộ ({type(error).__name__}); dữ liệu thu thập đã được lưu."
        report.update(status="partial", message=message)
        run.error("analysis", message)
    finally:
        _save(db, run, report, emit, mode)
