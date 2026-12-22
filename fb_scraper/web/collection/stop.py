"""Kết thúc riêng cây worker và dọn các tab nó sở hữu, giữ Chrome của người dùng."""

import asyncio
import json
import logging
import os
import re
import sqlite3
from pathlib import Path
from urllib.parse import urlparse

import psutil

log = logging.getLogger(__name__)


def terminate_worker(process):
    """Windows venv có thể gồm redirector + Python con; phải kết thúc cả hai."""
    browsers = {
        "chrome.exe",
        "chromium.exe",
        "msedge.exe",
        "chrome",
        "chromium",
        Path(os.getenv("CHROME_EXECUTABLE", "chrome.exe")).name.casefold(),
    }
    try:
        root = psutil.Process(process.pid)
    except psutil.NoSuchProcess:
        return
    owned, pending = [], [root]
    while pending:
        item = pending.pop()
        try:
            if item.name().casefold() in browsers:
                continue  # Không đi vào cây con của Chrome đang giữ phiên đăng nhập.
            owned.append(item)
            pending.extend(item.children())
        except psutil.NoSuchProcess:
            continue
    for item in reversed(owned):
        try:
            item.terminate()
        except psutil.NoSuchProcess:
            pass
    _, alive = psutil.wait_procs(owned, timeout=1)
    for item in alive:
        try:
            item.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(alive, timeout=1)


def cleanup_tabs(path):
    try:
        with Path(path).open(encoding="utf-8") as source:
            value = json.loads(source.read(1024 * 1024))
        asyncio.run(_close_tabs(value.get("sessions", [])))
    except (OSError, ValueError, TimeoutError):
        log.debug("Không có tab worker còn kết nối để dọn.", exc_info=True)


async def _close_tabs(sessions):
    from aiohttp import ClientError, ClientSession, ClientTimeout

    async with ClientSession(trust_env=False, timeout=ClientTimeout(total=2)) as http:
        for session in sessions:
            endpoint = session.get("endpoint", "")
            parsed = urlparse(endpoint)
            if (
                parsed.scheme not in {"ws", "wss"}
                or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
                or parsed.username
                or parsed.password
                or not parsed.path.startswith("/devtools/browser/")
            ):
                continue
            targets = [
                target
                for target in session.get("targets", [])
                if isinstance(target, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", target)
            ]
            try:
                async with asyncio.timeout(2):
                    async with http.ws_connect(endpoint) as socket:
                        for index, target in enumerate(targets, 1):
                            await socket.send_json(
                                {
                                    "id": index,
                                    "method": "Target.closeTarget",
                                    "params": {"targetId": target},
                                }
                            )
                        waiting = set(range(1, len(targets) + 1))
                        while waiting:
                            waiting.discard((await socket.receive_json()).get("id"))
            except (TimeoutError, ClientError, TypeError):
                log.debug("Chrome đã ngắt kết nối trong lúc dọn tab worker.")


def mark_cancelled(job_id):
    """Khép đúng lượt bị cưỡng bức, giữ nguyên bài/bình luận đã commit."""
    from fb_scraper.storage import database as storage
    from fb_scraper.storage.schema import now

    if not storage.DB_PATH.exists():
        return
    try:
        db = sqlite3.connect(storage.DB_PATH, timeout=1)
        try:
            with db:
                db.execute(
                    "UPDATE crawl_runs SET status='cancelled',finished_at=?,stop_reason='user_cancelled_forced',"
                    "posts_found=(SELECT count(DISTINCT post_key) FROM crawl_observations WHERE run_id=crawl_runs.id),"
                    "posts_saved=(SELECT count(DISTINCT post_key) FROM crawl_observations WHERE run_id=crawl_runs.id AND outcome='saved') "
                    "WHERE job_id=? AND status='running'",
                    (now(), job_id),
                )
        finally:
            db.close()
    except sqlite3.Error:
        log.warning(
            "Chưa cập nhật được trạng thái lượt đã dừng; dữ liệu đã commit được giữ.", exc_info=True
        )
