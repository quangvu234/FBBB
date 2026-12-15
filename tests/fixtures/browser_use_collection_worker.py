"""Worker, Chrome, SDK và SQLite thật; trang/model giả, không gọi dịch vụ bên ngoài."""
from contextlib import asynccontextmanager
import os
from pathlib import Path
import socket
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from playwright.async_api import async_playwright
from fb_scraper.browser import connection
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.browser_use import runtime
from fb_scraper.storage import database as storage
from fb_scraper.web.collection import worker

URL = "https://www.facebook.com/fixture/posts/123456789"
TEXT = "Tuyển cộng tác viên làm nhiệm vụ. Nạp tiền để nhận hoa hồng."
original_browser, original_sdk = connection.browser_context, runtime.sdk
calls = []


def sdk():
    Agent, Browser, Tools, Result, ChatOpenAI = original_sdk()
    async def response(self, messages, output_format=None, **kwargs):
        from browser_use.llm.views import ChatInvokeCompletion
        calls.append(1)
        assert len(calls) == 1, "Only one fake model call should be needed"
        completion = output_format.model_validate({"evaluation_previous_goal": "Fixture source opened", "memory": "",
            "next_goal": "Collect visible fixture post", "action": [{"collect_visible_posts": {}}]})
        return ChatInvokeCompletion(completion=completion, usage=None)
    ChatOpenAI.ainvoke = response
    return Agent, Browser, Tools, Result, ChatOpenAI


with tempfile.TemporaryDirectory(prefix="fb-worker-collection-") as temporary:
    folder = Path(temporary)
    with socket.socket() as socket_probe:
        socket_probe.bind(("127.0.0.1", 0))
        port = socket_probe.getsockname()[1]

    @asynccontextmanager
    async def browser():
        async with async_playwright() as playwright:
            owner = await playwright.chromium.launch_persistent_context(str(folder / "chrome"),
                executable_path=str(find_chrome()), headless=True,
                args=[f"--remote-debugging-port={port}", "--remote-debugging-address=127.0.0.1"])
            async def serve(route):
                html = f'<html><meta charset="utf-8"><main role="main"><div role="article"><h2><a href="https://www.facebook.com/fixture">Tác giả thử</a></h2><span aria-label="Công khai">Công khai</span><div data-ad-preview="message">{TEXT}</div><a href="{URL}">1 giờ trước</a><button>Thích</button><button>Bình luận</button><button>Chia sẻ</button></div></main></html>'
                if "/posts/123456789" in route.request.url:
                    html = f'<html><meta charset="utf-8"><main role="main"><div role="article"><h2><a href="https://www.facebook.com/fixture">Tác giả thử</a></h2><span aria-label="Công khai">Công khai</span><div data-ad-preview="message">{TEXT}</div><a href="{URL}">1 giờ trước</a><button>Thích</button><button>Bình luận</button><button>Chia sẻ</button></div></main></html>'
                html = html.replace('<main', '<div role="dialog" hidden>PRIVATE_NOTIFICATION_MARKER</div><main', 1)
                await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
            await owner.route("https://www.facebook.com/**", serve)
            try:
                async with original_browser() as context:
                    yield context
            finally:
                await owner.close()

    settings = {"api_key": "fake-key-only", "base_url": "http://127.0.0.1:1/v1", "timeout": 10}
    with patch.dict(os.environ, {"USE_SYSTEM_CHROME": "0", "USE_LOCAL_BROWSER": "1",
            "CHROME_USER_DATA_DIR": str(folder / "chrome"), "CHROME_PROFILE_DIRECTORY": "Default",
            "BROWSER_CDP_URL": f"http://127.0.0.1:{port}"}), \
         patch.multiple(storage, DATA=folder, IMG_DIR=folder / "images", DB_PATH=folder / "posts.db", JSONL_PATH=folder / "posts.jsonl"), \
         patch.object(connection, "browser_context", browser), patch.object(runtime, "sdk", sdk), \
         patch.object(runtime.config, "load", return_value=settings), patch.object(worker, "setup_logging"):
        result = worker.main()
        db = storage.init_db()
        try:
            count = db.execute("SELECT count(*) FROM posts").fetchone()[0]
        finally:
            db.close()
        print(f"BROWSER_WORKER_DONE:{result}:{count}", flush=True)
        raise SystemExit(result)
