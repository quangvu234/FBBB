"""Endpoints FreeLLMAPI; POST được server bảo vệ bằng token/same-origin như API phân tích."""
import re
import sqlite3
from contextlib import nullcontext

from fb_scraper.analysis.ai import batch, client, config, inputs, service

PREFIX = "/api/analysis/ai/"


def handle_get(path, params=None):
    try:
        if path == PREFIX + "config":
            return config.public(), 200
        if path == PREFIX + "batch":
            with inputs.connect() as db:
                available = db.execute("SELECT count(*) FROM posts").fetchone()[0]
            return {**batch.QUEUE.state(), "available_posts": available}, 200
        if path == PREFIX + "posts":
            return service.list_posts(params or {}), 200
        match = re.fullmatch(PREFIX + r"posts/(\d+)", path)
        if match:
            return service.history(int(match[1])), 200
        return {"error": "Không có API FreeLLMAPI này."}, 404
    except (ValueError, OSError, sqlite3.Error):
        return {"error": "Không đọc được cấu hình hoặc lịch sử FreeLLMAPI. Kiểm tra dữ liệu cục bộ."}, 400


def handle_post(path, payload, manager=None):
    from fb_scraper.web.collection.analysis import crawl_ai_running
    # Cùng khóa với JobManager.start để thao tác xếp hàng/cấu hình không đua với lượt crawl AI.
    with getattr(manager, "lock", nullcontext()):
        blocked = {PREFIX + name for name in ("config", "clear-key", "analyze", "batch/start", "batch/resume", "batch/retry-failed")}
        if crawl_ai_running(manager) and path in blocked:
            return {"error": "Lượt thu thập kèm AI đang chạy. Hãy dừng hoặc chờ hoàn tất trước khi đổi cấu hình/phân tích riêng.",
                    "code": "crawl_ai_busy"}, 409
        if path in {PREFIX + name for name in ("config", "clear-key", "batch/start", "batch/resume", "batch/retry-failed")}:
            return _handle_post(path, payload)
    return _handle_post(path, payload)


def _handle_post(path, payload):
    try:
        if path == PREFIX + "batch/start":
            return batch.QUEUE.start(payload.get("interval", 15)), 202
        if path == PREFIX + "batch/pause":
            return batch.QUEUE.pause(), 200
        if path == PREFIX + "batch/resume":
            return batch.QUEUE.resume(), 202
        if path == PREFIX + "batch/retry-failed":
            return batch.QUEUE.retry_failed(), 202
        if batch.QUEUE.active() and path in {PREFIX + name for name in ("config", "clear-key", "test", "analyze")}:
            raise client.AIError("Hàng đợi đang chạy. Hãy tạm dừng trước khi đổi cấu hình hoặc phân tích riêng.", "batch_busy")
        if path == PREFIX + "config":
            return config.save(payload), 200
        if path == PREFIX + "clear-key":
            return config.clear_key(), 200
        if path == PREFIX + "test":
            return client.test_connection(config.load()), 200
        if path == PREFIX + "preview":
            return inputs.prepare(payload, config.load()), 200
        if path == PREFIX + "analyze":
            return service.analyze(payload), 200
        return {"error": "Không có API FreeLLMAPI này."}, 404
    except client.AIError as error:
        return {"error": str(error), "code": error.code}, 400
    except ValueError as error:
        # Chỉ các lỗi thông báo đã kiểm soát, không echo payload/key/provider body.
        return {"error": str(error)}, 400
    except (OSError, sqlite3.Error):
        return {"error": "Không lưu/đọc được dữ liệu FreeLLMAPI cục bộ. Hãy kiểm tra quyền truy cập."}, 400
