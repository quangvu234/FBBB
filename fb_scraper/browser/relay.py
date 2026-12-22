"""Relay CDP: cô lập tab collector, ghi nhận quyền sở hữu và dọn đúng tài nguyên."""

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path
from uuid import uuid4

from fb_scraper.browser.targets import CollectorTargets

OBSERVER = ContextVar("collector_target_observer", default=None)


class Registry:
    def __init__(self, path):
        self.path = Path(path)
        self.sessions = {}

    def observe(self, endpoint, targets):
        self.sessions.setdefault(endpoint, set()).update(targets)
        value = {
            "pid": os.getpid(),
            "sessions": [
                {"endpoint": key, "targets": sorted(ids)} for key, ids in self.sessions.items()
            ],
        }
        temporary = self.path.with_suffix(".new")
        temporary.write_text(json.dumps(value), encoding="utf-8")
        os.replace(temporary, self.path)


log = logging.getLogger(__name__)


@asynccontextmanager
async def collector_endpoint(endpoint, *, enabled=True):
    if not enabled:
        yield endpoint
        return
    from aiohttp import ClientError, ClientSession, ClientTimeout, WSMsgType, web

    created, sockets = set(), set()
    observer = OBSERVER.get()
    runner = None

    async def disconnect(socket):
        try:
            await asyncio.wait_for(socket.close(), timeout=2)
        except (TimeoutError, ClientError):
            pass

    async with ClientSession(trust_env=False, timeout=ClientTimeout(total=None, connect=5)) as http:
        upstream = endpoint
        if not upstream.startswith(("ws://", "wss://")):
            async with http.get(
                upstream.rstrip("/") + "/json/version", timeout=ClientTimeout(total=5)
            ) as response:
                response.raise_for_status()
                upstream = (await response.json())["webSocketDebuggerUrl"]

        async def relay(request):
            guard = CollectorTargets(created)
            try:
                remote = await asyncio.wait_for(
                    http.ws_connect(upstream, max_msg_size=200 * 1024 * 1024), timeout=5
                )
            except (TimeoutError, ClientError):
                return web.json_response({"error": "Chrome CDP handshake failed"}, status=502)
            client = web.WebSocketResponse(max_msg_size=200 * 1024 * 1024)
            async with remote:
                await client.prepare(request)
                sockets.update((client, remote))

                async def commands():
                    async for frame in client:
                        if frame.type == WSMsgType.TEXT:
                            message = json.loads(frame.data)
                            error = guard.request(message)
                            await client.send_json(error) if error else await remote.send_json(
                                message
                            )

                async def events():
                    internal_id = 0
                    async for frame in remote:
                        if frame.type != WSMsgType.TEXT:
                            continue
                        message = json.loads(frame.data)
                        if message.get("id", 0) < 0:
                            continue
                        before = len(created)
                        responses = guard.response(message)
                        if len(created) != before and observer:
                            observer(upstream, created)
                        for value in responses:
                            await client.send_json(value)
                        while guard.rejected:
                            session, parent = guard.rejected.pop()
                            internal_id -= 1
                            detach = {
                                "id": internal_id,
                                "method": "Target.detachFromTarget",
                                "params": {"sessionId": session},
                            }
                            if parent:
                                detach["sessionId"] = parent
                            await remote.send_json(detach)

                tasks = [asyncio.create_task(commands()), asyncio.create_task(events())]
                try:
                    done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                finally:
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
                    sockets.discard(client)
                    sockets.discard(remote)
            return client

        try:
            app, path = web.Application(), "/" + uuid4().hex
            app.router.add_get(path, relay)
            runner = web.AppRunner(app, shutdown_timeout=2, access_log=None)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            port = site._server.sockets[0].getsockname()[1]
            yield f"ws://127.0.0.1:{port}{path}"
        finally:
            await asyncio.gather(
                *(disconnect(socket) for socket in tuple(sockets)), return_exceptions=True
            )
            if runner:
                await runner.cleanup()
            if created:
                # Chỉ đóng target do kết nối này tạo; không đóng tab có sẵn/Chrome.
                try:
                    async with asyncio.timeout(3):
                        async with http.ws_connect(upstream) as cleanup:
                            for index, target in enumerate(created, 1):
                                await cleanup.send_json(
                                    {
                                        "id": index,
                                        "method": "Target.closeTarget",
                                        "params": {"targetId": target},
                                    }
                                )
                            waiting = set(range(1, len(created) + 1))
                            while waiting:
                                value = await cleanup.receive_json()
                                waiting.discard(value.get("id"))
                except (TimeoutError, ClientError, TypeError):
                    log.warning(
                        "Không hoàn tất việc đóng tab tạm của collector; Chrome vẫn được giữ mở."
                    )
