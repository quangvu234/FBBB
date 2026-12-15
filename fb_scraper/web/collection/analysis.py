"""Phân tích đúng các bài thuộc lượt thu thập, không chạy lại toàn database."""
import asyncio
import json

from fb_scraper.analysis.ai import batch, client, config, endpoints, service

INTERVAL = 15
PAUSE_CODES = {"authentication", "rate_limit", "connection", "timeout", "upstream_unavailable"}


def validate_start(mode, model=None):
    if mode in {None, "none"}:
        return None
    if mode != "ai":
        raise ValueError("Chỉ hỗ trợ phân tích bằng AI.")
    settings = config.load()
    selected = endpoints.model_id("freellmapi", model if model is not None else settings["model"])
    if not settings["api_key"]:
        raise ValueError("Chưa có Unified API key. Mở Phân tích → Phân tích AI để cấu hình FreeLLMAPI trước.")
    if batch.QUEUE.active():
        raise RuntimeError("Hàng đợi AI đang chạy. Hãy tạm dừng trước khi thu thập kèm phân tích AI.")
    return selected


def acquire(mode, model=None):
    if mode in {None, "none"}:
        return False
    validate_start(mode, model)
    if not service.LOCK.acquire(blocking=False):
        raise RuntimeError("AI đang xử lý yêu cầu khác. Hãy chờ trước khi bắt đầu lượt thu thập kèm AI.")
    return True


def release(leased):
    if leased:
        service.LOCK.release()


def crawl_ai_running(manager):
    current = manager.snapshot().get("current") if manager else None
    return bool(current and (current.get("analysis_mode") == "ai" or current.get("crawler") == "browser_use")
                and current["status"] in {"running", "stopping"})


def _save(db, run, report, emit, overall_mode):
    saved = {key: value for key, value in report.items()
             if key != "pending_post_ids" or report["status"] != "running"}
    run.config["analysis"] = saved
    with db:
        db.execute("UPDATE crawl_runs SET config=? WHERE id=?", (json.dumps(run.config, ensure_ascii=False), run.id))
    emit(type="analysis", phase="analysis", analysis_mode=overall_mode,
         analysis={key: value for key, value in saved.items() if key != "pending_post_ids"},
         label=f"Phân tích AI: "
               f"{report['processed']}/{report['total']} bài · {report['failed']} lỗi")


async def _infer(post_id, model=None):
    """Chờ yêu cầu đang gửi; JobManager kết thúc worker nếu quá hạn dừng."""
    overrides = {"model": model} if model is not None else {}
    pending = asyncio.create_task(asyncio.to_thread(service.analyze, {"post_id": post_id}, **overrides))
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


async def analyze(db, run, mode, emit, *, model=None):
    if mode in {None, "none"}:
        return
    if mode != "ai":
        raise ValueError("Chỉ hỗ trợ phân tích bằng AI.")
    await _analyze_method(db, run, "ai", emit, overall_mode="ai", model=model)


async def _analyze_method(db, run, mode, emit, *, overall_mode, model):
    identities = [row[0] for row in db.execute(
        "SELECT DISTINCT post_id FROM post_hits WHERE run_id=? ORDER BY post_id", (run.id,))]
    if not identities:
        return
    report = {"mode": mode, "status": "running", "total": len(identities), "processed": 0,
              "succeeded": 0, "cached": 0, "failed": 0, "tokens": 0, "pending_post_ids": identities[:]}
    _save(db, run, report, emit, overall_mode)
    try:
        settings = config.load()
        report["model"] = model or settings["model"]
        for index, identity in enumerate(identities):
            result, error, stopped = await _infer(identity, model)
            if error:
                run.error(f"analysis:post:{identity}", error)
                if getattr(error, "code", "") in PAUSE_CODES:
                    report.update(status="paused", message=str(error))
                    if stopped:
                        raise asyncio.CancelledError()
                    break
                report["failed"] += 1
            else:
                report["cached" if result["cached"] else "succeeded"] += 1
                report["tokens"] += 0 if result["cached"] else result["usage"].get("total_tokens", 0)
            report["processed"] += 1
            report["pending_post_ids"] = identities[index + 1:]
            _save(db, run, report, emit, overall_mode)
            if stopped:
                raise asyncio.CancelledError()
            if index + 1 < len(identities) and (error or not result["cached"]):
                await asyncio.sleep(INTERVAL)
        if report["status"] == "running":
            report["status"] = "partial" if report["failed"] else "completed"
    except asyncio.CancelledError:
        report["status"] = "cancelled"
        raise
    except Exception as error:
        message = f"Phân tích lỗi cục bộ ({type(error).__name__}); dữ liệu thu thập đã được lưu."
        report.update(status="partial", message=message)
        run.error("analysis", message)
    finally:
        _save(db, run, report, emit, overall_mode)
