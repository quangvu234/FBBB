"""Giới hạn khởi động Chrome độc lập với timeout model; hủy không đợi SDK vô hạn."""
import asyncio
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch
from playwright.async_api import Error as PlaywrightError

from fb_scraper.browser_use.startup import connect, open_source, BrowserStartupError
from fb_scraper.browser_use.scope import connection


class StartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_disconnected_error_keeps_network_code_and_stops_before_sdk(self):
        url = 'https://www.facebook.com/search/posts?q=test'
        page = SimpleNamespace(goto=AsyncMock(side_effect=PlaywrightError('Page.goto: net::ERR_INTERNET_DISCONNECTED')),
                               wait_for_selector=AsyncMock(), url='about:blank')
        with patch('fb_scraper.common.page_actions.asyncio.sleep', new=AsyncMock()), \
             self.assertRaisesRegex(BrowserStartupError, 'ERR_INTERNET_DISCONNECTED.*Chưa gọi AI'):
            await open_source(page, url, lambda **_: None)
        self.assertEqual(page.goto.await_count, 2)

    async def test_source_opens_before_sdk_and_timeout_does_not_fall_through_to_ai(self):
        url = "https://www.facebook.com/search/posts?q=test"
        page = SimpleNamespace(goto=AsyncMock(), wait_for_selector=AsyncMock(), url=url)
        self.assertEqual(await open_source(page, url, lambda **_: None), url)
        page.goto.assert_awaited_once_with(url, wait_until="commit", timeout=30000)
        page.goto.side_effect = TimeoutError()
        with self.assertRaisesRegex(BrowserStartupError, "Chưa gọi AI"):
            await open_source(page, url, lambda **_: None)

    async def test_invalid_source_blank_and_login_redirect_stop_before_sdk(self):
        page = SimpleNamespace(goto=AsyncMock(), wait_for_selector=AsyncMock(), url="about:blank")
        for url in ("about:blank", "https://example.com/"):
            with self.assertRaises(BrowserStartupError):
                await open_source(page, url, lambda **_: None)
        page.goto.assert_not_awaited()
        for url in ("about:blank", "https://www.facebook.com/login/", "https://example.com/"):
            page.url = url
            with self.assertRaises(BrowserStartupError):
                await open_source(page, "https://www.facebook.com/", lambda **_: None)

    async def test_success_has_explicit_progress_and_no_abort(self):
        browser = SimpleNamespace(start=AsyncMock())
        abort, events = AsyncMock(), []
        await connect(browser, lambda **event: events.append(event), abort=abort)
        self.assertIn("chưa gọi AI", events[0]["label"])
        self.assertIn("đã kết nối", events[1]["label"])
        abort.assert_not_awaited()

    async def test_timeout_aborts_even_when_sdk_waits_for_cleanup_after_cancel(self):
        released = asyncio.Event()
        async def stubborn():
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                await released.wait()
        browser = SimpleNamespace(start=stubborn, _intentional_stop=False)
        abort = AsyncMock(side_effect=released.set)
        start = monotonic()
        with self.assertRaises(BrowserStartupError):
            await connect(browser, lambda **_: None, abort=abort, timeout=.01)
        self.assertLess(monotonic() - start, 1)
        self.assertTrue(browser._intentional_stop)
        abort.assert_awaited_once()

    async def test_user_cancel_is_preserved_and_connection_is_aborted(self):
        entered, released = asyncio.Event(), asyncio.Event()
        async def start():
            entered.set()
            await released.wait()
        abort = AsyncMock(side_effect=released.set)
        task = asyncio.create_task(connect(SimpleNamespace(start=start), lambda **_: None, abort=abort))
        await entered.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        abort.assert_awaited_once()

    async def test_connect_error_is_actionable_and_not_an_ai_retry(self):
        browser = SimpleNamespace(start=AsyncMock(side_effect=OSError("fake CDP failure")))
        with self.assertRaisesRegex(BrowserStartupError, "Chưa gọi AI"):
            await connect(browser, lambda **_: None)
        browser.start.assert_awaited_once()

    async def test_relay_does_not_claim_connected_before_chrome_accepts_websocket(self):
        try:
            from aiohttp import ClientSession, WSServerHandshakeError, web
        except ImportError:
            self.skipTest("Optional aiohttp is not installed")
        app = web.Application()
        app.router.add_get("/blocked", lambda _request: web.Response(status=403))
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = site._server.sockets[0].getsockname()[1]
        page = SimpleNamespace(is_closed=lambda: False, close=AsyncMock())
        diagnostic = SimpleNamespace(send=AsyncMock(return_value={"targetInfo": {"targetId": "owned"}}), detach=AsyncMock())
        context = SimpleNamespace(new_page=AsyncMock(return_value=page), new_cdp_session=AsyncMock(return_value=diagnostic))
        try:
            with patch("fb_scraper.browser_use.scope.get_cdp_url", return_value=f"ws://127.0.0.1:{port}/blocked"):
                async with connection(context) as endpoint:
                    async with ClientSession(trust_env=False) as http:
                        with self.assertRaises(WSServerHandshakeError) as failure:
                            await http.ws_connect(str(endpoint))
                        self.assertEqual(failure.exception.status, 502)
                context.new_page.reset_mock()
                page.close.reset_mock()
                async with connection(context, page=page) as endpoint:
                    self.assertIs(endpoint.page, page)
                context.new_page.assert_not_awaited()
                page.close.assert_not_awaited()
        finally:
            await runner.cleanup()
