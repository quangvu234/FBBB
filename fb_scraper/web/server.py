"""HTTP server cục bộ cho giao diện, không cần cài thêm framework."""

import argparse
import asyncio
import hmac
import json
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from pydantic import ValidationError

from fb_scraper.common.logs import get_logger
from fb_scraper.web import data, startup
from fb_scraper.web.activity import Activity
from fb_scraper.web.analysis_pages import redirect, render_page
from fb_scraper.web.api import analysis as analysis_api
from fb_scraper.web.assets import ASSETS
from fb_scraper.web.collection import api as collection_api
from fb_scraper.web.collection.jobs import JobManager
from fb_scraper.web.collection.pages import render_page as render_collection_page
from fb_scraper.web.dashboard.service import dashboard

log = get_logger(__name__)
# Tải dataset lên trang Phân tích được gửi dạng base64 trong JSON (tối đa 20 MB tệp gốc).
UPLOAD_LIMIT = 28 * 1024 * 1024


class AppServer(ThreadingHTTPServer):
    daemon_threads = True
    # Nhiều tab có thể tải đồng thời CSS, module JS và trạng thái tác vụ.
    request_queue_size = 64

    def server_bind(self):
        # Windows SO_REUSEADDR có thể cho hai server cùng nhận cổng, gây chạy lặp hàng đợi.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def __init__(self, address, manager=None):
        super().__init__(address, Handler)
        self.manager = manager or JobManager()
        self.activity = Activity()
        self.token = secrets.token_urlsafe(32)
        self.browser_cache = (0, False)
        from fb_scraper.media.jobs import MediaJobs

        self.media_manager = MediaJobs()

    def server_close(self):
        if hasattr(self, "media_manager"):
            self.media_manager.close()
        super().server_close()

    def browser_ready(self):
        checked, ready = self.browser_cache
        if time.monotonic() - checked < 5:
            return ready
        from fb_scraper.browser.launcher import _debugging_ready
        from fb_scraper.browser.settings import get_cdp_url

        try:
            endpoint = get_cdp_url()
            parsed = urlparse(endpoint)
            if parsed.scheme in {"ws", "wss"}:
                with socket.create_connection((parsed.hostname, parsed.port), timeout=0.4):
                    ready = True
            else:
                ready = _debugging_ready(endpoint)
        except (OSError, ValueError, RuntimeError):
            ready = False
        self.browser_cache = (time.monotonic(), ready)
        return ready


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def valid_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}

    def respond(self, payload, status=200, content_type="application/json"):
        body = (
            json.dumps(payload, ensure_ascii=False).encode("utf-8")
            if content_type == "application/json"
            else payload
        )
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Navigation can cancel an in-flight read; there is no client left to answer.
            self.close_connection = True

    def do_GET(self):
        if not self.valid_host():
            return self.respond({"error": "Host không hợp lệ."}, 403)
        parsed = urlparse(self.path)
        path = parsed.path
        destination = redirect(path, parsed.query)
        if destination:
            self.send_response(302)
            self.send_header("Location", destination)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        path = path.replace("/api/analysis/groq/", "/api/analysis/ai/", 1)
        try:
            page = render_collection_page(path) or render_page(path)
            if page is not None:
                return self.respond(page, content_type="text/html")
            if path in ASSETS:
                filename, mime = ASSETS[path]
                return self.respond(filename.read_bytes(), content_type=mime)
            if path == "/api/activity":
                return self.respond(self.server.activity.snapshot(self.server.manager))
            if path == "/api/health":
                return self.respond(startup.identity())
            if path == "/api/av/file":
                from fb_scraper.web.media_api import stream_file

                return stream_file(self, parse_qs(parsed.query))
            if path == "/api/av" or path.startswith("/api/av/"):
                from fb_scraper.web.media_api import get

                return self.respond(get(path, parse_qs(parsed.query), self.server.media_manager))
            if path == "/api/dashboard":
                return self.respond(dashboard(parse_qs(parsed.query)))
            if path.startswith("/api/media/"):
                media = data.media_file(
                    int(path[len("/api/media/") :]), parse_qs(parsed.query).get("sha256", [None])[0]
                )
                return (
                    self.respond(media[0], content_type=media[1])
                    if media
                    else self.respond({"error": "Không tìm thấy ảnh."}, 404)
                )
            if path == "/api/state":
                snapshot = self.server.manager.snapshot()
                known = {job["id"] for job in snapshot["history"]}
                snapshot["history"] += [
                    job for job in data.crawl_history() if job["id"] not in known
                ]
                snapshot["history"].sort(key=lambda item: item["started_at"], reverse=True)
                return self.respond(
                    {
                        **snapshot,
                        "stats": data.summary(),
                        "browser_ready": self.server.browser_ready(),
                        "token": self.server.token,
                    }
                )
            if path == "/api/posts":
                params = parse_qs(parsed.query)
                offset = max(0, min(int(params.get("offset", ["0"])[0]), 1000000))
                limit = max(1, min(int(params.get("limit", ["12"])[0]), 100))
                return self.respond(
                    data.list_posts(
                        params.get("q", [""])[0][:500],
                        offset,
                        limit,
                        level=params.get("level", [""])[0],
                        source=params.get("source", [""])[0],
                        scope=params,
                    )
                )
            if path.startswith("/api/posts/"):
                post = data.get_post(unquote(path[len("/api/posts/") :]))
                return self.respond(
                    post if post else {"error": "Không tìm thấy bài viết."}, 200 if post else 404
                )
            if path.startswith("/api/collect/"):
                result = collection_api.handle_get(path, parse_qs(parsed.query))
                return self.respond(
                    *(result or ({"error": "Không tìm thấy thao tác thu thập."}, 404))
                )
            if path.startswith("/api/analysis/"):
                result, status = analysis_api.handle_get(path, parse_qs(parsed.query))
                if status == "text/csv":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/csv; charset=utf-8")
                    name = (
                        f"{parse_qs(parsed.query).get('kind', ['authors'])[0]}.csv"
                        if "/actors" in path
                        else "ai_assessments.csv"
                    )
                    self.send_header(
                        "Content-Disposition",
                        f'attachment; filename="{name if name in ("authors.csv", "places.csv", "ai_assessments.csv") else "authors.csv"}"',
                    )
                    self.send_header("Content-Length", str(len(result)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(result)
                    return
                return self.respond(result, status)
            if path == "/api/export":
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="posts.jsonl"')
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                for line in data.export_lines():
                    self.wfile.write(line.encode("utf-8"))
                return
            return self.respond({"error": "Không tìm thấy đường dẫn."}, 404)
        except (ValueError, OSError) as error:
            return self.respond({"error": str(error)}, 400)
        except Exception as error:
            log.exception("Lỗi xử lý GET %s", path)
            return self.respond({"error": f"Chưa đọc được dữ liệu: {error}"}, 503)

    def read_body(self, limit=65536):
        """Đọc thân request (mặc định tối đa 64 KB) trước khi trả lời, kể cả khi sẽ từ chối.

        Trên Windows, đóng kết nối khi còn dữ liệu chưa đọc làm socket gửi RST; client
        nhận WinError 10053 thay vì mã lỗi 403/415 mà server đã gửi.
        """
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if not 0 < length <= limit:
            return None
        return self.rfile.read(length)

    def valid_mutation(self):
        expected = {
            f"http://127.0.0.1:{self.server.server_port}",
            f"http://localhost:{self.server.server_port}",
        }
        origin = self.headers.get("Origin")
        return (origin is None or origin in expected) and hmac.compare_digest(
            self.headers.get("X-Scraper-Token", ""), self.server.token
        )

    def do_POST(self):
        if urlparse(self.path).path == "/api/av/upload":
            from fb_scraper.web.media_api import upload

            return upload(self)
        large_payload = self.path in {
            "/api/analysis/import",
            "/api/analysis/ai/batch/start",
            "/api/analysis/ai/preview",
            "/api/analysis/ai/analyze",
        }
        body = self.read_body(UPLOAD_LIMIT if large_payload else 65536)
        if not self.valid_host():
            return self.respond({"error": "Host không hợp lệ."}, 403)
        expected_origins = {
            f"http://127.0.0.1:{self.server.server_port}",
            f"http://localhost:{self.server.server_port}",
        }
        origin = self.headers.get("Origin")
        token = self.headers.get("X-Scraper-Token", "")
        if (origin is not None and origin not in expected_origins) or not hmac.compare_digest(
            token, self.server.token
        ):
            return self.respond({"error": "Phiên giao diện hết hạn. Hãy tải lại trang."}, 403)
        if self.headers.get_content_type() != "application/json":
            return self.respond({"error": "Yêu cầu phải là JSON."}, 415)
        try:
            if body is None:
                return self.respond({"error": "Đầu vào quá lớn hoặc rỗng."}, 400)
            payload = json.loads(body)
            if self.path.startswith("/api/av/"):
                from fb_scraper.web.media_api import post

                return self.respond(
                    *self.server.activity.perform(
                        self.path,
                        payload,
                        lambda: (post(self.path, payload, self.server.media_manager), 202),
                    )
                )
            if self.path.startswith("/api/collect/") or self.path in {"/api/run", "/api/stop"}:
                result = collection_api.handle_post(self.path, payload, self.server.manager)
                return self.respond(
                    *(result or ({"error": "Không tìm thấy thao tác thu thập."}, 404))
                )
            if self.path == "/api/browser":
                return self.respond(
                    {"job_id": self.server.manager.start({"action": "browser"})}, 202
                )
            if self.path.startswith("/api/analysis/"):
                if not isinstance(payload, dict):
                    raise ValueError("Dữ liệu phải là object JSON.")
                path = self.path.replace("/api/analysis/groq/", "/api/analysis/ai/", 1)
                result, status = self.server.activity.perform(
                    path,
                    payload,
                    lambda: analysis_api.handle_post(path, payload, self.server.manager),
                )
                return self.respond(result, status)
            return self.respond({"error": "Không tìm thấy thao tác."}, 404)
        except ValidationError as error:
            return self.respond(
                {
                    "error": "Dữ liệu không hợp lệ. Kiểm tra nguồn, số bài (1–500) và bình luận (0–5000).",
                    "details": error.errors(include_context=False, include_input=False),
                },
                400,
            )
        except (ValueError, TypeError) as error:
            return self.respond({"error": str(error)}, 400)
        except KeyError as error:
            return self.respond({"error": f"Thiếu trường {error}."}, 400)
        except RuntimeError as error:
            return self.respond({"error": str(error)}, 409)
        except Exception as error:
            log.exception("Lỗi xử lý POST %s", self.path)
            return self.respond({"error": f"Chưa khởi động được: {error}"}, 500)


def open_startup_tabs(url):
    try:
        from fb_scraper.browser.workspace import open_workspace

        asyncio.run(open_workspace(url))
    except Exception as error:
        log.warning("Không tự mở được Chrome và giao diện", exc_info=True)
        print(f"Chưa tự mở được Chrome: {error}\nBạn có thể mở giao diện tại {url}.", flush=True)


def run_cli(argv=None):
    parser = argparse.ArgumentParser(description="Mở giao diện thu thập Facebook trên máy này.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument(
        "--open", action="store_true", help="tự mở giao diện và Facebook trong Chrome của project"
    )
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Cổng phải nằm trong khoảng 1–65535.")
    if startup.reuse_ui(args.port, args.open, open_startup_tabs):
        return
    try:
        server = AppServer(("127.0.0.1", args.port))
    except OSError as error:
        if startup.reuse_ui(args.port, args.open, open_startup_tabs):
            return
        parser.exit(1, f"Không mở được giao diện tại cổng {args.port}: {error}. Thử --port khác.\n")
    from fb_scraper.storage.database import init_db

    try:
        database = init_db()
    except Exception:
        server.manager.close()
        server.server_close()
        raise
    database.close()
    server.media_manager.start()
    from fb_scraper.web.collection.schedules import Scheduler

    scheduler = Scheduler(server.manager)
    scheduler.start()
    url = f"http://127.0.0.1:{server.server_port}"
    print(
        f"Giao diện thu thập: {url}\nGiữ terminal này mở. Nhấn Ctrl+C để tắt giao diện.", flush=True
    )
    if args.open:
        # Server phục vụ ngay để tab giao diện có thể tải trong lúc Chrome kết nối.
        threading.Thread(target=open_startup_tabs, args=(url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐang đóng giao diện…", flush=True)
    finally:
        scheduler.close()
        server.manager.close()
        server.server_close()
