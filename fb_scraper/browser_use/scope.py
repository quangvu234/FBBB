"""CDP relay chỉ công bố tab của lượt crawl, giữ nguyên các tab Chrome khác."""
import asyncio
from contextlib import asynccontextmanager
import json
from uuid import uuid4

from fb_scraper.browser.settings import get_cdp_url
from fb_scraper.common.urls import FACEBOOK_HOSTS
from urllib.parse import urlparse


def allowed(url):
    return url == "about:blank" or (urlparse(url).scheme in {"http", "https"} and urlparse(url).hostname in FACEBOOK_HOSTS)


class TargetScope:
    def __init__(self, target):
        self.targets = {target}
        self.sessions = set()
        self.pending = {}

    def request(self, message):
        method, params = message.get("method", ""), message.get("params", {})
        target = params.get("targetId")
        blocked = (method in {"Browser.close", "Target.closeTarget", "Target.createTarget", "Target.disposeBrowserContext", "Browser.setWindowBounds"}
                   or target is not None and target not in self.targets
                   or message.get("sessionId") is not None and message["sessionId"] not in self.sessions
                   or method in {"Target.createTarget", "Page.navigate"} and not allowed(params.get("url", "")))
        if blocked:
            response = {"id": message["id"], "error": {"code": -32000, "message": "Target is outside the crawl session"}}
            if message.get("sessionId"):
                response["sessionId"] = message["sessionId"]
            return response
        self.pending[message["id"]] = method
        return None

    def response(self, message):
        if "id" in message:
            method = self.pending.pop(message["id"], None)
            result = message.get("result", {})
            if method == "Target.attachToTarget" and result.get("sessionId"):
                self.sessions.add(result["sessionId"])
            if method == "Target.getTargets":
                result["targetInfos"] = [t for t in result.get("targetInfos", []) if t["targetId"] in self.targets]
            return message
        params = message.get("params", {})
        info = params.get("targetInfo", {})
        target = info.get("targetId", params.get("targetId"))
        method = message.get("method", "")
        if method == "Target.detachedFromTarget" and params.get("sessionId") not in self.sessions:
            return None
        if target is not None and target not in self.targets:
            return None
        if method == "Target.attachedToTarget":
            if params.get("sessionId"):
                self.sessions.add(params["sessionId"])
        if message.get("sessionId") is not None and message["sessionId"] not in self.sessions:
            return None
        return message


class Endpoint(str):
    def __new__(cls, url, abort, *, page=None):
        value = super().__new__(cls, url)
        value.abort = abort
        value.page = page
        return value


@asynccontextmanager
async def connection(context, *, page=None):
    """Cùng hồ sơ đăng nhập, kết nối riêng chỉ thấy tab do agent sở hữu."""
    from aiohttp import ClientSession, ClientTimeout, ClientError, WSMsgType, web
    owns_page = page is None
    if owns_page:
        page = await context.new_page()
    runner = None
    sockets = set()

    async def abort():
        tasks = [asyncio.create_task(socket.close()) for socket in tuple(sockets)]
        if tasks:
            _, pending = await asyncio.wait(tasks, timeout=2)
            for task in pending:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    try:
        diagnostic = await context.new_cdp_session(page)
        try:
            target = (await diagnostic.send("Target.getTargetInfo"))["targetInfo"]["targetId"]
        finally:
            await diagnostic.detach()
        async with ClientSession(trust_env=False, timeout=ClientTimeout(total=None, connect=5, sock_connect=5)) as http:
            upstream = get_cdp_url()
            if not upstream.startswith(("ws://", "wss://")):
                async with http.get(upstream.rstrip("/") + "/json/version", timeout=ClientTimeout(total=10)) as response:
                    response.raise_for_status()
                    upstream = (await response.json())["webSocketDebuggerUrl"]

            async def relay(request):
                scope = TargetScope(target)
                client = web.WebSocketResponse(max_msg_size=200 * 1024 * 1024)
                try:
                    remote = await asyncio.wait_for(http.ws_connect(upstream, max_msg_size=200 * 1024 * 1024), timeout=10)
                except (TimeoutError, ClientError):
                    return web.json_response({"error": "Chrome CDP handshake failed or timed out"}, status=502)
                await client.prepare(request)
                sockets.update((client, remote))
                async with remote:
                    async def commands():
                        async for frame in client:
                            if frame.type == WSMsgType.TEXT:
                                message = json.loads(frame.data)
                                error = scope.request(message)
                                await client.send_json(error) if error else await remote.send_json(message)
                    async def events():
                        async for frame in remote:
                            if frame.type == WSMsgType.TEXT:
                                message = scope.response(json.loads(frame.data))
                                if message is not None:
                                    await client.send_json(message)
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

            app, path = web.Application(), "/" + uuid4().hex
            app.router.add_get(path, relay)
            runner = web.AppRunner(app, shutdown_timeout=2, access_log=None)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            port = site._server.sockets[0].getsockname()[1]
            yield Endpoint(f"ws://127.0.0.1:{port}{path}", abort, page=page)
    finally:
        await abort()
        if runner:
            await runner.cleanup()
        if owns_page and not page.is_closed():
            await page.close()
