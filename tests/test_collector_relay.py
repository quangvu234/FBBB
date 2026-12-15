"""Chrome thật: tab người dùng chạy JavaScript vô hạn không chặn collector mới."""
import asyncio
from contextlib import asynccontextmanager
import socket
import tempfile
import unittest

from playwright.async_api import async_playwright, TimeoutError as BrowserTimeout

from fb_scraper.browser.launcher import find_chrome
from fb_scraper.browser.relay import collector_endpoint


class CollectorRelayTests(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def chrome(self):
        try:
            executable = find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        with tempfile.TemporaryDirectory(prefix="fb-collector-relay-test-") as profile:
            async with async_playwright() as playwright:
                context = await playwright.chromium.launch_persistent_context(profile, executable_path=str(executable),
                    headless=True, args=[f"--remote-debugging-port={port}", "--remote-debugging-address=127.0.0.1"])
                try:
                    yield playwright, context, f"http://127.0.0.1:{port}"
                finally:
                    await context.close()

    async def test_frozen_existing_tab_does_not_block_new_collector_and_is_preserved(self):
        async with self.chrome() as (playwright, context, endpoint):
            existing = context.pages[0]
            await context.route("https://frozen.example/**", lambda route: route.fulfill(content_type="text/html", body="<h1>Existing page</h1>"))
            await existing.goto("https://frozen.example/")
            session = await context.new_cdp_session(existing)
            await session.send("Runtime.evaluate", {"expression": "setTimeout(()=>{while(true){}},100); true"})
            await asyncio.sleep(.3)
            try:
                with self.assertRaises(BrowserTimeout):
                    await playwright.chromium.connect_over_cdp(endpoint, timeout=1000)
                async with collector_endpoint(endpoint) as isolated:
                    browser = await playwright.chromium.connect_over_cdp(isolated, timeout=5000, no_defaults=True)
                    own = browser.contexts[0]
                    self.assertEqual(own.pages, [], "Old frozen tab must not be initialized")
                    page = await own.new_page()
                    await page.goto("data:text/html,<h1>Fresh collector</h1>")
                    self.assertEqual(await page.inner_text("h1"), "Fresh collector")
                    helper = await own.new_page()
                    await helper.goto("data:text/html,<h1>Comment helper</h1>")
                    self.assertEqual(len(own.pages), 2)
                    self.assertFalse(existing.is_closed())
                self.assertFalse(existing.is_closed(), "Cleanup must not close the user's frozen tab")
                self.assertTrue(page.is_closed())
                self.assertTrue(helper.is_closed())
            finally:
                await asyncio.wait_for(session.send("Runtime.terminateExecution"), timeout=5)
                await session.detach()

    async def test_existing_ui_and_inputs_stay_unchanged_and_cancel_cleans_only_new_tabs(self):
        async with self.chrome() as (playwright, context, endpoint):
            existing = context.pages[0]
            await existing.goto('data:text/html,<input value="unsaved-user-input">')
            with self.assertRaises(asyncio.CancelledError):
                async with collector_endpoint(endpoint) as isolated:
                    browser = await playwright.chromium.connect_over_cdp(isolated, timeout=5000, no_defaults=True)
                    page = await browser.contexts[0].new_page()
                    await page.goto("data:text/html,<h1>Own</h1>")
                    with self.assertRaisesRegex(Exception, "outside the collector"):
                        root = await browser.contexts[0].new_cdp_session(page)
                        await root.send("Browser.close")
                    raise asyncio.CancelledError()
            self.assertFalse(existing.is_closed())
            self.assertEqual(await existing.locator("input").input_value(), "unsaved-user-input")
            self.assertTrue(page.is_closed())

    async def test_disabled_relay_passes_through_without_touching_browser(self):
        async with collector_endpoint("http://127.0.0.1:1", enabled=False) as endpoint:
            self.assertEqual(endpoint, "http://127.0.0.1:1")
