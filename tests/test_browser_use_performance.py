"""Giảm số yêu cầu, chặn payload lớn và không bỏ bài ẩn danh trong nhóm công khai."""
import json
from types import SimpleNamespace
import unittest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import httpx

from fb_scraper.browser_use.model import RequestBudget, MAX_REQUEST_BYTES
from fb_scraper.browser_use.model import GatewayUnavailable
from fb_scraper.browser_use.capture import PublicContext, PublicUnavailable
from fb_scraper.browser_use.capture import from_page
from tests.test_browser_use import POST, SNAPSHOT, TEXT, URL
from tests.persistence_fixtures import PersistenceFixture


class BrowserUsePerformanceTests(unittest.IsolatedAsyncioTestCase):
    async def test_large_payload_is_blocked_before_counting_or_sending_request(self):
        events = []
        budget = RequestBudget(90, lambda **event: events.append(event))
        self.assertEqual(budget.timeout, 90)
        with self.assertRaises(ValueError):
            await budget.request(httpx.Request("POST", "http://127.0.0.1:1/v1/chat/completions", content=b"x" * (MAX_REQUEST_BYTES + 1)))
        self.assertEqual(budget.requests, 0)
        self.assertEqual(events, [])
        await budget.request(httpx.Request("POST", "http://127.0.0.1:1/v1/chat/completions", json={"test": True}))
        self.assertEqual(budget.requests, 1)
        self.assertIn("90s", events[0]["label"])

    async def test_upstream_errors_have_specific_safe_messages(self):
        budget = RequestBudget(20, lambda **_: None)
        for status in (413, 429, 503):
            await budget.response(httpx.Response(status))
            self.assertIn(str(status), budget.error)
        self.assertEqual(budget.timeout, 20)

    async def test_http_timeout_is_explained_without_retry_or_real_network(self):
        budget, calls = RequestBudget(90, lambda **_: None), []
        async def timeout(request):
            calls.append(1)
            raise httpx.ReadTimeout("fake timeout")
        async with httpx.AsyncClient(transport=httpx.MockTransport(timeout),
            event_hooks={"request": [budget.request], "response": [budget.response]}) as client:
            with self.assertRaises(httpx.ReadTimeout):
                await client.post("http://127.0.0.1:1/v1/chat/completions", json={"test": True})
        self.assertEqual(len(calls), 1)
        self.assertIn("90s", budget.failure())

    async def test_anonymous_public_group_checked_once_and_cached(self):
        group = "https://www.facebook.com/groups/123"
        first = {**POST, "url": group + "/posts/456", "author": "Người tham gia ẩn danh"}
        snapshot = {**SNAPSHOT, "url": first["url"], "labels": [], "text": first["author"] + "\n" + TEXT}
        page = SimpleNamespace(close=AsyncMock())
        context = SimpleNamespace(new_page=AsyncMock(return_value=page))
        public = PublicContext(context, {"url": "https://www.facebook.com/search/posts?q=test"}, False, lambda **_: None)
        with patch("fb_scraper.browser_use.capture.scrape_entity", new=AsyncMock(return_value={"privacy": "public", "collection_status": "ok"})) as reader:
            self.assertEqual((await public.validate(first, snapshot))["author"], first["author"])
            second = {**first, "url": group + "/posts/789"}
            self.assertTrue(await public.validate(second, {**snapshot, "url": second["url"]}))
        reader.assert_awaited_once()
        page.close.assert_awaited_once()

    async def test_private_group_is_not_accepted_as_public(self):
        page = SimpleNamespace(close=AsyncMock())
        public = PublicContext(SimpleNamespace(new_page=AsyncMock(return_value=page)), {"url": URL}, False, lambda **_: None)
        post = {**POST, "url": "https://www.facebook.com/groups/123/posts/456"}
        with patch("fb_scraper.browser_use.capture.scrape_entity", new=AsyncMock(return_value={"privacy": "private"})), self.assertRaises(PublicUnavailable):
            await public.validate(post, {**SNAPSHOT, "url": post["url"], "labels": []})

    async def test_group_public_icon_is_recognized_without_fetching_group_again(self):
        public = PublicContext(object(), {"url": URL}, False, lambda **_: None)
        with patch("fb_scraper.browser_use.capture.scrape_entity", new=AsyncMock()) as reader:
            result = await public.validate(POST, {**SNAPSHOT, "labels": ["Nhóm Công khai"]})
        self.assertEqual(result["text"], TEXT)
        reader.assert_not_awaited()

    async def test_fast_capture_uses_only_matching_permalink_and_never_calls_a_model(self):
        raw = {"text": TEXT, "author": POST["author"], "imgs": [], "labels": ["Công khai"],
               "links": [{"href": URL, "text": "9 giờ trước"}], "stats_text": TEXT}
        snapshot = {**SNAPSHOT, "text": SNAPSHOT["text"] + "\n9 giờ trước"}
        page = SimpleNamespace(evaluate=AsyncMock(side_effect=[json.dumps(snapshot), json.dumps([raw])]))
        public = PublicContext(object(), {"url": URL}, False, lambda **_: None)
        result = await from_page(page, public)
        self.assertEqual(result["text"], TEXT)
        self.assertEqual(result["post_id"], "123456789")
        raw["links"][0]["href"] = URL.replace("123456789", "999999999")
        page.evaluate.side_effect = [json.dumps(snapshot), json.dumps([raw])]
        self.assertIsNone(await from_page(page, public))


class GatewayStopTests(PersistenceFixture, unittest.IsolatedAsyncioTestCase):
    async def test_loading_source_keeps_failure_reason_and_does_not_analyze_zero_posts(self):
        from contextlib import asynccontextmanager
        from fb_scraper.browser import connection
        from fb_scraper.browser_use import collector
        from fb_scraper.browser_use.startup import PageNotReady
        from fb_scraper.web.collection import worker, analysis
        @asynccontextmanager
        async def browser():
            yield object()
        reason = 'Facebook vẫn đang tải/chưa có nội dung sau 30 giây.'
        with patch.object(connection, 'browser_context', new=browser), \
             patch.object(collector, 'collect', new=AsyncMock(side_effect=PageNotReady(reason))), \
             patch.object(worker, 'watch_stop'), patch.object(worker, 'emit') as emit, \
             patch.object(analysis, 'analyze', new=AsyncMock()) as analyze:
            with self.assertRaises(PageNotReady):
                await worker.collect({'plan': [{'kind': 'keyword', 'value': 'test'}], 'options': {},
                    'crawler': 'browser_use', 'browser_use_model': 'test', 'analysis_mode': 'ai'})
        analyze.assert_not_awaited()
        self.assertEqual(emit.call_args.kwargs['label'], 'Không hoàn tất nguồn: ' + reason)

    async def test_fatal_gateway_error_keeps_saved_posts_and_skips_other_sources_and_ai_analysis(self):
        from fb_scraper.browser import connection
        from fb_scraper.browser_use import collector
        from fb_scraper.storage import database as storage
        from fb_scraper.web.collection import worker, analysis as collection_analysis
        db = storage.init_db()
        self.addCleanup(db.close)
        @asynccontextmanager
        async def browser():
            yield object()
        async def fail(_context, database, *_args):
            storage.save_post(database, {"post_id": "saved-before-error", "text": TEXT})
            raise GatewayUnavailable("Nhà cung cấp AI đang quá tải (503)")
        with patch.object(connection, "browser_context", new=browser), patch.object(collector, "collect", side_effect=fail) as crawl, \
             patch.object(worker, "watch_stop"), patch.object(worker, "emit"), patch.object(collection_analysis, "analyze", new=AsyncMock()) as analysis:
            with self.assertRaises(GatewayUnavailable):
                await worker.collect({"plan": [{"kind": "keyword", "value": "a"}, {"kind": "keyword", "value": "b"}],
                    "options": {}, "crawler": "browser_use", "browser_use_model": "test", "analysis_mode": "ai"})
        crawl.assert_awaited_once()
        analysis.assert_not_awaited()
        self.assertEqual(db.execute("SELECT count(*) FROM posts").fetchone()[0], 1)
