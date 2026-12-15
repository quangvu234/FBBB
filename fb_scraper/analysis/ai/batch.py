"""Hàng đợi AI tuần tự: lưu trạng thái nguyên tử, chạy, tạm dừng và tiếp tục."""
import json
import os
import tempfile
import threading
import time

from fb_scraper.storage import database as storage
from fb_scraper.storage.schema import now
from fb_scraper.analysis.ai import client, config, inputs, service


def read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or not isinstance(value.get("items"), list):
            raise ValueError()
        return value
    except FileNotFoundError:
        return {"status": "idle", "items": [], "message": "Chưa có lượt phân tích tất cả."}
    except (OSError, ValueError):
        raise ValueError("Không đọc được hàng đợi FreeLLMAPI cục bộ. Chưa bắt đầu yêu cầu AI.") from None


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".ai-batch-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def summary(value):
    items = value["items"]
    counts = {key: sum(item["status"] == key for item in items) for key in ("pending", "done", "cached", "failed")}
    return {**{key: entry for key, entry in value.items() if key != "items"}, **counts,
            "total": len(items), "processed": counts["done"] + counts["cached"] + counts["failed"],
            "errors": [{"post_id": item["post_id"], "error": item.get("error", "")}
                       for item in items if item["status"] == "failed"][-10:]}


ACTIVE = {"running", "waiting", "pausing"}


class BatchQueue:
    def __init__(self, path=None):
        self.path = path
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.thread = None

    def _path(self):
        if self.path:
            return self.path
        target = storage.DATA / ".ai-batch.json"
        legacy = storage.DATA / ".groq-batch.json"
        if legacy.exists():
            if not target.exists():
                write(target, read(legacy))
            else:
                read(target)
            legacy.unlink()
        return target

    def active(self):
        return bool(self.thread and self.thread.is_alive())

    def _load(self):
        state = read(self._path())
        if state["status"] in ACTIVE and not self.active():
            state.update(status="paused", current_post_id=None, next_retry_at=None,
                         message="Server đã khởi động lại. Bấm Tiếp tục để xử lý các bài còn lại.")
            write(self._path(), state)
        return state

    def state(self):
        with self.lock:
            return summary(self._load())

    def _launch(self, state):
        self.stop.clear()
        state.update(status="running", message="Đang xử lý toàn bộ bài theo thứ tự ID.",
                     current_post_id=None, next_retry_at=None)
        write(self._path(), state)
        self.thread = threading.Thread(target=self._run, daemon=True, name="ai-all-posts")
        self.thread.start()
        return summary(state)

    def start(self, interval=15):
        if type(interval) not in (int, float) or not 0 <= interval <= 120:
            raise ValueError("Thời gian nghỉ giữa các yêu cầu phải từ 0 đến 120 giây.")
        with self.lock:
            if self.active():
                raise ValueError("Hàng đợi AI đang chạy. Hãy chờ hoặc tạm dừng.")
            if not config.load()["api_key"]:
                raise ValueError("Hãy lưu API key trước khi phân tích tất cả.")
            with inputs.connect() as db:
                identities = [row[0] for row in db.execute("SELECT id FROM posts ORDER BY id")]
            if not identities:
                raise ValueError("Chưa có bài viết để phân tích.")
            state = {"started_at": now(), "interval": interval, "tokens": 0,
                     "items": [{"post_id": key, "status": "pending"} for key in identities]}
            return self._launch(state)

    def pause(self):
        with self.lock:
            state = self._load()
            if self.active():
                self.stop.set()
                state.update(status="pausing", message="Đang tạm dừng; chờ yêu cầu hiện tại kết thúc.")
                write(self._path(), state)
            return summary(state)

    def resume(self):
        with self.lock:
            if self.active():
                raise ValueError("Hàng đợi AI vẫn đang chạy hoặc đang tạm dừng.")
            state = self._load()
            if not any(item["status"] == "pending" for item in state["items"]):
                raise ValueError("Không có bài còn chờ. Bấm Phân tích tất cả để tạo lượt mới.")
            if not config.load()["api_key"]:
                raise ValueError("Hãy lưu API key trước khi tiếp tục.")
            return self._launch(state)

    def retry_failed(self):
        """Chỉ xếp lại bài lỗi; giữ bài thành công và xử lý tiếp bài còn chờ."""
        with self.lock:
            if self.active():
                raise ValueError("Hãy tạm dừng và chờ yêu cầu hiện tại kết thúc trước khi thử lại bài lỗi.")
            state = self._load()
            if not any(item["status"] == "failed" for item in state["items"]):
                raise ValueError("Không có bài lỗi để thử lại trong hàng đợi này.")
            if not config.load()["api_key"]:
                raise ValueError("Hãy lưu API key trước khi thử lại.")
            state["items"] = [{"post_id": item["post_id"], "status": "pending"}
                              if item["status"] == "failed" else item for item in state["items"]]
            state.pop("finished_at", None)
            return self._launch(state)

    def _update(self, **changes):
        with self.lock:
            state = read(self._path())
            state.update(changes)
            write(self._path(), state)

    def _finish_item(self, index, **changes):
        with self.lock:
            state = read(self._path())
            tokens = changes.pop("tokens", 0)
            state["tokens"] += tokens
            state["items"][index].update(changes)
            state["current_post_id"] = None
            write(self._path(), state)

    def _wait(self, seconds):
        deadline = time.time() + seconds
        self._update(next_retry_at=deadline)
        while not self.stop.is_set() and time.time() < deadline:
            self.stop.wait(min(1, max(0, deadline - time.time())))
        self._update(next_retry_at=None)

    def _process(self, index, post_id):
        attempts = 0
        while not self.stop.is_set():
            self._update(current_post_id=post_id, status="running", message=f"Đang phân tích bài #{post_id}.")
            try:
                result = service.analyze({"post_id": post_id})
                self._finish_item(index, status="cached" if result["cached"] else "done",
                                  assessment_id=result.get("id"),
                                  tokens=0 if result["cached"] else result["usage"].get("total_tokens", 0))
                return not result["cached"]
            except client.AIError as error:
                if error.code == "busy":
                    self.stop.wait(1)
                    continue
                if error.code == "rate_limit":
                    attempts += 1
                    if error.retry_after is not None and error.retry_after <= 300 and attempts <= 3:
                        self._update(status="waiting", message="Chạm hạn mức AI, đang chờ theo Retry-After.")
                        self._wait(error.retry_after)
                        continue
                if error.code in {"rate_limit", "authentication", "connection", "timeout", "upstream_unavailable"}:
                    self._update(status="paused", current_post_id=None, message=str(error))
                    return None
                self._finish_item(index, status="failed", error=str(error), code=error.code)
                return True
            except ValueError as error:
                self._finish_item(index, status="failed", error=str(error))
                return False
        return None

    def _run(self):
        try:
            with self.lock:
                initial = read(self._path())
            for index, item in enumerate(initial["items"]):
                if self.stop.is_set():
                    break
                if item["status"] != "pending":
                    continue
                needs_delay = self._process(index, item["post_id"])
                if needs_delay is None:
                    break
                if needs_delay and any(other["status"] == "pending" for other in initial["items"][index + 1:]):
                    self._wait(initial["interval"])
            with self.lock:
                state = read(self._path())
                pending = any(item["status"] == "pending" for item in state["items"])
                state.update(current_post_id=None, next_retry_at=None)
                if not pending:
                    state.update(status="completed", finished_at=now(), message="Đã xử lý hết hàng đợi. Xem số bài lỗi nếu có.")
                elif self.stop.is_set() or state["status"] != "paused":
                    state.update(status="paused", message="Đã tạm dừng. Có thể tiếp tục các bài còn lại.")
                write(self._path(), state)
        except Exception:
            # Không lưu exception thô: có thể chứa dữ liệu bài hoặc thông tin transport.
            self._update(status="paused", current_post_id=None, message="Hàng đợi gặp lỗi cục bộ; hãy kiểm tra và tiếp tục.")


QUEUE = BatchQueue()
