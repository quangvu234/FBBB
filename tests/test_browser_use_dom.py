"""Tái hiện hộp Thông báo ẩn của Facebook bằng DOM thật, không gọi AI."""
import json
from types import SimpleNamespace
import unittest

from playwright.async_api import async_playwright

from fb_scraper.browser.launcher import find_chrome
from fb_scraper.browser_use.extraction import LINKS_JS, CARDS_JS, observed_card
from fb_scraper.posts.reader import EXTRACT_JS
from fb_scraper.browser_use.extraction import SNAPSHOT_JS, EXPAND_JS, verify
from fb_scraper.browser_use.startup import READY_JS, wait, PageNotReady
from tests.test_browser_use import URL, TEXT, POST


class BrowserUseDOMTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(executable_path=str(chrome), headless=True)
        self.page = await self.browser.new_page()
        await self.page.route("**/*", lambda route: route.fulfill(body="<html></html>", content_type="text/html"))
        await self.page.goto(URL)

    async def asyncTearDown(self):
        if hasattr(self, "browser"):
            await self.browser.close()
            await self.playwright.stop()

    def article(self):
        return f'<article><h2>Tác giả thử</h2><span aria-label="Công khai">Công khai</span><p>{TEXT}</p><a href="{URL}">1h</a></article>'

    async def test_hidden_notifications_do_not_hide_main_content_or_pollute_evidence(self):
        for attributes in ('hidden', 'style="display:none"', 'style="visibility:hidden"', 'aria-hidden="true"'):
            with self.subTest(attributes=attributes):
                await self.page.set_content(f'<div role="dialog" {attributes}>PRIVATE_NOTIFICATION_MARKER<a href="https://www.facebook.com/other/posts/999">Notification</a></div><main>{self.article()}</main>')
                state = await self.page.evaluate(READY_JS)
                self.assertTrue(state["ready"], "Posts in main must remain readable beside hidden dialog")
                snapshot = await self.page.evaluate(SNAPSHOT_JS)
                self.assertNotIn("PRIVATE_NOTIFICATION_MARKER", snapshot["text"])
                self.assertEqual(verify(POST, snapshot)["text"], TEXT)
                links = await self.page.evaluate(LINKS_JS)
                self.assertEqual([item["url"] for item in links["links"]], [URL])

    async def test_visible_post_dialog_takes_precedence_over_feed(self):
        await self.page.set_content(f'<main><article>Unrelated feed content</article></main><div role="dialog">{self.article()}</div>')
        self.assertTrue((await self.page.evaluate(READY_JS))["ready"])
        snapshot = await self.page.evaluate(SNAPSHOT_JS)
        self.assertNotIn("Unrelated feed content", snapshot["text"])
        self.assertEqual(verify(POST, snapshot)["text"], TEXT)

    async def test_non_post_or_hidden_article_does_not_hide_valid_feed_cards(self):
        noise = '<div role="article"><h2>Khối thông tin</h2><p>Nội dung không phải bài viết Facebook.</p><a href="https://www.facebook.com/example">Hồ sơ</a></div>'
        post = f'<div><h2>Tác giả thử</h2><div data-ad-preview="message">{TEXT}</div><span aria-label="Công khai"></span><a href="{URL}">1h</a><div role="button">Thích</div><div role="button">Bình luận</div><div role="button">Chia sẻ</div></div>'
        source = {'url': URL, 'name': 'fixture'}
        for prefix in (noise, '<div role="article" hidden>' + self.article() + '</div>'):
            await self.page.set_content('<main>' + prefix + '<div role="feed">' + post + '</div></main>')
            for script in (CARDS_JS, EXTRACT_JS):
                raw = await self.page.evaluate(script)
                self.assertEqual(len(raw), 1)
                result = observed_card(raw[0], source, self.page.url)
                self.assertIsNotNone(result)
                self.assertEqual(result[1]['text'], TEXT)

    async def test_expand_only_clicks_visible_buttons_in_content(self):
        await self.page.set_content('<div role="dialog" hidden><button onclick="window.hiddenClick=true">Xem thêm</button></div><main><button onclick="window.postClick=true">Xem thêm</button></main><button onclick="window.outsideClick=true">Xem thêm</button>')
        self.assertEqual(await self.page.evaluate(EXPAND_JS), 1)
        self.assertEqual(await self.page.evaluate('({post:!!window.postClick,hidden:!!window.hiddenClick,outside:!!window.outsideClick})'),
                         {"post": True, "hidden": False, "outside": False})

    async def test_still_waits_for_actual_posts_and_uses_configured_timeout(self):
        await self.page.set_content('<div role="dialog" hidden>PRIVATE_NOTIFICATION_MARKER</div><main>Đang tải...</main>')
        async def evaluate(script):
            return json.dumps(await self.page.evaluate(script))
        page = SimpleNamespace(evaluate=evaluate)
        with self.assertRaisesRegex(PageNotReady, "sau 0 giây"):
            await wait(page, lambda **_: None, timeout=0)
        await self.page.evaluate('(html)=>setTimeout(()=>document.querySelector("main").innerHTML=html,100)', self.article())
        await wait(page, lambda **_: None, timeout=2)
