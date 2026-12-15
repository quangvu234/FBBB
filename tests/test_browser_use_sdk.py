"""SDK Browser Use thật + Chrome tạm; mọi trang và phản hồi model đều là dữ liệu giả."""
import asyncio
import json
import socket
import tempfile
import unittest
from unittest.mock import patch

from playwright.async_api import async_playwright

from fb_scraper.browser.launcher import find_chrome
from fb_scraper.browser_use import config, runtime, scope
from fb_scraper.browser_use import startup
from fb_scraper.common.models import CollectionOptions
from tests.test_browser_use import POST, TEXT, URL


class BrowserUseSDKTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_sdk_drives_temporary_chrome_and_capture_without_external_api(self):
        await self.run_sdk_case(native=False)

    async def test_fast_capture_saves_two_posts_in_three_model_calls(self):
        await self.run_sdk_case(native=True)

    async def test_real_sdk_does_not_retry_empty_action(self):
        await self.run_sdk_case(native=False, empty_action=True)

    async def test_loading_feed_stops_before_calling_model(self):
        await self.run_sdk_case(native=False, loading=True)

    async def test_delayed_feed_is_ready_before_first_model_call(self):
        await self.run_sdk_case(native=True, feed_collection=True, delayed=True)

    async def test_hidden_notification_dialog_does_not_block_agent_or_post_verification(self):
        await self.run_sdk_case(native=True, hidden_dialog=True)

    async def test_agent_collects_from_feed_scrolls_and_collects_new_posts_without_opening_permalinks(self):
        await self.run_sdk_case(native=True, feed_collection=True, hidden_dialog=True)

    async def run_sdk_case(self, native, empty_action=False, loading=False, hidden_dialog=False, feed_collection=False, delayed=False):
        if not config.public()["ready"]:
            self.skipTest("Optional Browser Use is not installed")
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        _agent, _browser, _tools, _result, ChatOpenAI = runtime.sdk()
        from browser_use.llm.views import ChatInvokeCompletion
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        saved, calls = [], []
        second_url = URL.replace("123456789", "123456790")
        actions = [{"list_post_links": {}}, {"navigate": {"url": URL, "new_tab": True}}, {"capture_post": {"post": POST}},
                   {"navigate": {"url": second_url, "new_tab": True}}, {"capture_post": {"post": {**POST, "url": second_url}}}]
        if native:
            actions = [actions[0], actions[1], actions[3]]
        if loading:
            actions = [{"collect_visible_posts": {}}] * 4
        if feed_collection:
            actions = [{"collect_visible_posts": {}}, {"scroll": {"down": True, "pages": 1}}, {"collect_visible_posts": {}}]

        async def response(_self, messages, output_format=None, **kwargs):
            calls.append(1)
            self.assertEqual(len(context.pages), 3, "Only one crawl tab in addition to the user's two tabs")
            self.assertEqual(source_requests.count("source"), 1, "Preopened source must not navigate twice")
            self.assertNotIn("PRIVATE_INTERFACE_MARKER", str(messages))
            self.assertNotIn("PRIVATE_NOTIFICATION_MARKER", str(messages))
            self.assertNotIn("http://127.0.0.1:8765/", str(messages))
            if delayed and len(calls) == 1:
                self.assertTrue((await borrowed.evaluate(startup.READY_JS))['ready'])
            if len(calls) == 2 and not loading and not feed_collection:
                self.assertIn(URL, str(messages[-1]), "Permalink must survive in agent memory, not only its count")
            action = actions[len(calls) - 1]
            output = output_format.model_validate({"evaluation_previous_goal": "Test page loaded", "memory": "Test",
                "next_goal": "Capture observed post", "action": [] if empty_action else [action]})
            return ChatInvokeCompletion(completion=output, usage=None)

        async def accept(post):
            saved.append(post)

        settings = {"api_key": "fake-test-key-only", "base_url": "http://127.0.0.1:1/v1", "timeout": 30}
        with tempfile.TemporaryDirectory(prefix="fb-sdk-test-") as profile:
            async with async_playwright() as p:
                context = await p.chromium.launch_persistent_context(profile, executable_path=str(chrome), headless=True,
                    args=[f"--remote-debugging-port={port}", "--remote-debugging-address=127.0.0.1"])
                try:
                    html = f'<html><head><meta charset="utf-8"></head><body><article><h2>Tác giả thử</h2><span aria-label="Công khai">Công khai</span><p>{TEXT}</p><a href="{URL}">Bài viết</a></article></body></html>'
                    if native:
                        html = f'<html><meta charset="utf-8"><body><main role="main"><div role="article"><h2><a href="https://www.facebook.com/example">Tác giả thử</a></h2><span aria-label="Công khai">Công khai</span><div data-ad-preview="message">{TEXT}</div><a href="{URL}">9 giờ trước</a><button>Thích</button><button>Bình luận</button><button>Chia sẻ</button></div></main></body></html>'
                    feed = f'<html><main><a id="hidden" href="#">2h</a></main><script>document.querySelector("a").addEventListener("focusin",()=>document.querySelector("a").href="{URL}")</script></html>'
                    if feed_collection:
                        card = html[html.index('<div role="article">'):html.index('</main>')]
                        second = card.replace(URL, second_url)
                        feed = f'<html><meta charset="utf-8"><main role="main" style="min-height:3000px">{card}<div id="more"></div></main><script>addEventListener("scroll",()=>document.querySelector("#more").innerHTML={json.dumps(second)},{{once:true}})</script></html>'
                    if loading:
                        feed = '<html><meta charset="utf-8"><main role="main">Đang tải...</main></html>'
                    if delayed:
                        feed = feed.replace(card, '<div id="skeleton">Đang tải...</div>')
                        feed += '<script>setTimeout(()=>document.querySelector("#skeleton").outerHTML='+json.dumps(card)+',250)</script>'
                    source_requests, permalink_requests = [], []
                    async def serve(route):
                        if '/posts/1234567' in route.request.url:
                            permalink_requests.append(route.request.url)
                        body = feed if "/search/posts" in route.request.url else html
                        if "/search/posts" in route.request.url:
                            source_requests.append("source")
                        if native and "/posts/" in route.request.url and "/search/" not in route.request.url:
                            body = body.replace(URL, route.request.url)
                        if "127.0.0.1:8765" in route.request.url:
                            body = "<html><title>PRIVATE_INTERFACE_MARKER</title><body>PRIVATE_INTERFACE_MARKER</body></html>"
                        if hidden_dialog:
                            body = body.replace("<main", '<div role="dialog" hidden>PRIVATE_NOTIFICATION_MARKER</div><main', 1)
                        await route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)
                    await context.route("**/*", serve)
                    interface = context.pages[0]
                    await interface.goto("http://127.0.0.1:8765/")
                    foreign = await context.new_page()
                    await foreign.goto("https://example.org/unrelated")
                    borrowed = await context.new_page() if native else None
                    with patch.object(ChatOpenAI, "ainvoke", new=response), patch.object(runtime.config, "load", return_value=settings), \
                         patch.object(scope, "get_cdp_url", return_value=f"http://127.0.0.1:{port}"), \
                         patch.object(runtime, 'CONTENT_TIMEOUT', 0 if loading else 30):
                        task = runtime.run({"url": "https://www.facebook.com/search/posts?q=test"},
                            CollectionOptions(max_posts=2), "test-model", 12, accept, lambda **_: None, context=context, page=borrowed)
                        if empty_action or loading:
                            with self.assertRaisesRegex(RuntimeError, "vẫn đang tải" if loading else "không tự gọi lại"):
                                await asyncio.wait_for(task, timeout=90)
                        else:
                            await asyncio.wait_for(task, timeout=90)
                    if empty_action or loading:
                        self.assertEqual(len(calls), 0 if loading else 1)
                        self.assertEqual(saved, [])
                        self.assertFalse(interface.is_closed())
                        return
                    self.assertEqual(len(saved), 2)
                    if feed_collection:
                        self.assertEqual(permalink_requests, [], 'Feed collection must not open each permalink')
                    self.assertEqual(saved[0]["text"], TEXT)
                    self.assertEqual(len(calls), 3 if native else 5)
                    self.assertFalse(interface.is_closed())
                    self.assertEqual(interface.url, "http://127.0.0.1:8765/")
                    self.assertEqual(foreign.url, "https://example.org/unrelated")
                    if borrowed:
                        self.assertFalse(borrowed.is_closed(), "Only the caller closes a borrowed tab")
                        await borrowed.close()
                    self.assertEqual(len(context.pages), 2, "No blank crawl tabs left after cleanup")
                    # Ngắt Browser Use không đóng tiến trình Chrome bên ngoài.
                    page = await context.new_page()
                    await page.goto(URL)
                    self.assertIn(TEXT, await page.inner_text("body"))
                finally:
                    await context.close()
