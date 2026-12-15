"""Relay CDP không công bố hay đóng tab của người dùng; link thật được giữ trong kết quả."""
import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fb_scraper.browser_use.scope import TargetScope
from fb_scraper.browser_use.extraction import discover, StallGuard
from tests.test_browser_use import URL


class TargetScopeTests(unittest.TestCase):
    def test_only_owned_target_is_discovered(self):
        scope = TargetScope("crawler")
        self.assertIsNone(scope.request({"id": 1, "method": "Target.getTargets"}))
        response = scope.response({"id": 1, "result": {"targetInfos": [
            {"targetId": "ui", "url": "http://127.0.0.1:8765/"}, {"targetId": "crawler", "url": "about:blank"}]}})
        self.assertEqual([t["targetId"] for t in response["result"]["targetInfos"]], ["crawler"])
        self.assertIsNone(scope.response({"method": "Target.targetCreated", "params": {"targetInfo": {"targetId": "ui"}}}))

    def test_foreign_target_close_and_browser_wide_actions_are_blocked(self):
        scope = TargetScope("crawler")
        for method, params in [("Target.closeTarget", {"targetId": "ui"}), ("Target.activateTarget", {"targetId": "ui"}),
                               ("Target.closeTarget", {"targetId": "crawler"}),
                               ("Target.attachToTarget", {"targetId": "ui"}), ("Browser.close", {}),
                               ("Target.createTarget", {"url": "about:blank"}),
                               ("Page.navigate", {"url": "http://127.0.0.1:8765/"})]:
            with self.subTest(method=method):
                self.assertIn("error", scope.request({"id": 3, "method": method, "params": params}))
        self.assertIsNone(scope.request({"id": 4, "method": "Page.navigate", "params": {"url": URL}}))

    def test_sessions_belong_to_own_target_and_do_not_leak_foreign_events(self):
        scope = TargetScope("crawler")
        event = {"method": "Target.attachedToTarget", "params": {"sessionId": "own", "targetInfo": {"targetId": "crawler"}}}
        self.assertEqual(scope.response(copy.deepcopy(event)), event)
        self.assertIsNone(scope.response({"method": "Page.frameNavigated", "sessionId": "foreign", "params": {}}))
        self.assertIsNone(scope.request({"id": 1, "method": "Runtime.evaluate", "sessionId": "own"}))
        self.assertIn("error", scope.request({"id": 2, "method": "Runtime.evaluate", "sessionId": "foreign"}))


class PermalinkTests(unittest.IsolatedAsyncioTestCase):
    def test_repeated_discovery_stops_but_new_links_or_capture_reset_counter(self):
        guard = StallGuard()
        data = {"page_url": URL, "posts": [{"url": URL}]}
        self.assertEqual([guard.repeated(data, 0) for _ in range(3)], [False, False, True])
        self.assertFalse(guard.repeated(data, 1))
        self.assertFalse(guard.repeated({"page_url": URL, "posts": []}, 1))

    async def test_only_real_unseen_canonical_post_links_are_returned(self):
        snapshot = {"url": "https://www.facebook.com/search/posts?q=test", "links": [
            {"url": URL, "text": "2h"}, {"url": URL + "?tracking=x", "text": "same"},
            {"url": "https://www.facebook.com/example", "text": "profile"}, {"url": "http://localhost/private", "text": "other"}]}
        page = SimpleNamespace(evaluate=AsyncMock(side_effect=[True, json.dumps(snapshot)]))
        with patch("fb_scraper.browser_use.extraction.asyncio.sleep", new=AsyncMock()):
            found = await discover(page, set())
        self.assertEqual(len(found["posts"]), 1)
        self.assertIn("123456789", found["posts"][0]["url"])
        page.evaluate.side_effect = [True, json.dumps(snapshot)]
        with patch("fb_scraper.browser_use.extraction.asyncio.sleep", new=AsyncMock()):
            self.assertEqual((await discover(page, {"123456789"}))["posts"], [])
