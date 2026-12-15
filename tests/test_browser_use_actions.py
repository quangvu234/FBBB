"""Không gọi lại AI khi action rỗng; không gọi AI khi Facebook chưa tải xong."""
import json
import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from pydantic import BaseModel, ConfigDict, Field

from fb_scraper.browser_use.model import response_model, checked_model
from fb_scraper.browser_use.model import GatewayUnavailable
from fb_scraper.browser_use import startup


class Tool(BaseModel):
    model_config = ConfigDict(extra="forbid")
    list_post_links: dict | None = None
    navigate: dict | None = None


class Response(BaseModel):
    action: list[Tool] = Field(default_factory=list)


class ActionTests(unittest.IsolatedAsyncioTestCase):
    def test_schema_requires_one_nonempty_tool_and_does_not_fabricate_actions(self):
        strict = response_model(Response)
        self.assertEqual(strict.model_json_schema()["properties"]["action"]["minItems"], 1)
        self.assertEqual(strict.model_json_schema()["properties"]["action"]["maxItems"], 1)
        for actions in ([], [{}], [{"list_post_links": {}, "navigate": {}}], [{"list_post_links": {}}, {"navigate": {}}]):
            with self.subTest(actions=actions), self.assertRaises(ValueError):
                strict.model_validate({"action": actions})
        self.assertEqual(strict.model_validate({"action": [{"list_post_links": {}}]}).action[0].list_post_links, {})

    async def test_invalid_empty_response_uses_one_request_without_repair_or_noop(self):
        calls = []
        class Model:
            async def ainvoke(self, _messages, output_format=None, **_kwargs):
                calls.append(output_format)
                return SimpleNamespace(completion=Response(action=[]))
        model = checked_model(Model)()
        with self.assertRaisesRegex(GatewayUnavailable, "không tự gọi lại"):
            await model.ainvoke([], output_format=Response)
        self.assertEqual(len(calls), 1)

    async def test_waits_for_real_content_locally(self):
        page = SimpleNamespace(evaluate=AsyncMock(side_effect=[True, json.dumps({"ready": False}), True, json.dumps({"ready": True})]))
        events = []
        with patch.object(startup, "monotonic", side_effect=[0, 0.1]), patch.object(startup.asyncio, "sleep", new=AsyncMock()) as sleep:
            await startup.wait(page, lambda **event: events.append(event))
        sleep.assert_awaited_once()
        self.assertIn("chưa gọi model", events[0]["label"])

    async def test_timeout_or_login_stops_before_model_request(self):
        for state in ({"ready": False}, {"login": True, "url": "https://www.facebook.com/login"}):
            page = SimpleNamespace(evaluate=AsyncMock(side_effect=[True, json.dumps(state)]))
            with patch.object(startup, "monotonic", side_effect=[0, 21]), self.assertRaises(startup.PageNotReady):
                await startup.wait(page, lambda **_: None)

    async def test_playwright_dictionary_is_read_without_extra_wait(self):
        page = SimpleNamespace(evaluate=AsyncMock(side_effect=[True, {'ready': True}]))
        self.assertTrue((await startup.wait(page, lambda **_: None))['ready'])

    async def test_stop_cancels_local_content_wait(self):
        entered = asyncio.Event()
        page = SimpleNamespace(evaluate=AsyncMock(return_value={'ready': False}))
        task = asyncio.create_task(startup.wait(page, lambda **_: entered.set()))
        await asyncio.wait_for(entered.wait(), timeout=1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=1)
