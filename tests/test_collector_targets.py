"""Target cũ bị treo không được Playwright khởi tạo hay tạm dừng."""
import unittest

from fb_scraper.browser.targets import CollectorTargets


def attached(target, session):
    return {"method": "Target.attachedToTarget", "params": {
        "targetInfo": {"targetId": target, "type": "page"}, "sessionId": session}}


class CollectorTargetTests(unittest.TestCase):
    def setUp(self):
        self.created = set()
        self.guard = CollectorTargets(self.created)

    def test_existing_tabs_are_hidden_detached_and_never_paused(self):
        request = {"id": 1, "method": "Target.setAutoAttach", "params": {"autoAttach": True, "waitForDebuggerOnStart": True}}
        self.assertIsNone(self.guard.request(request))
        self.assertFalse(request["params"]["waitForDebuggerOnStart"])
        self.assertEqual(self.guard.response(attached("old-frozen-facebook", "old-session")), [])
        self.assertEqual(self.guard.rejected, [("old-session", None)])
        self.assertFalse(self.created)

    def test_new_page_attach_is_replayed_before_create_response(self):
        self.guard.request({"id": 2, "method": "Target.createTarget", "params": {"url": "about:blank"}})
        event = attached("own", "own-session")
        self.assertEqual(self.guard.response(event), [])
        result = {"id": 2, "result": {"targetId": "own"}}
        self.assertEqual(self.guard.response(result), [event, result])
        self.assertEqual(self.created, {"own"})
        self.assertIsNone(self.guard.request({"id": 3, "method": "Runtime.evaluate", "sessionId": "own-session"}))
        error = self.guard.request({"id": 4, "method": "Browser.close", "sessionId": "own-session"})
        self.assertEqual(error["sessionId"], "own-session", "CDP error must reach the matching session callback")

    def test_foreign_and_failed_creation_do_not_become_owned(self):
        self.guard.request({"id": 2, "method": "Target.createTarget", "params": {"url": "about:blank"}})
        self.guard.response(attached("user-tab", "foreign"))
        self.guard.response({"id": 2, "error": {"message": "fake failure"}})
        self.assertFalse(self.created)
        self.assertEqual(self.guard.rejected, [("foreign", None)])
        for command in ({"id": 3, "method": "Target.closeTarget", "params": {"targetId": "user-tab"}},
                        {"id": 4, "method": "Runtime.evaluate", "sessionId": "foreign"},
                        {"id": 5, "method": "Browser.close"}):
            self.assertIn("error", self.guard.request(command))

    def test_overlapping_creations_and_child_sessions_are_kept_separate(self):
        for index in (1, 2):
            self.guard.request({"id": index, "method": "Target.createTarget", "params": {"url": "about:blank"}})
            self.guard.response(attached(f"own-{index}", f"session-{index}"))
        self.guard.response({"id": 1, "result": {"targetId": "own-1"}})
        self.guard.response({"id": 2, "result": {"targetId": "own-2"}})
        child = {**attached("iframe", "child-session"), "sessionId": "session-1"}
        self.assertEqual(self.guard.response(child), [child])
        self.assertIn("child-session", self.guard.sessions)
        self.assertEqual(self.created, {"own-1", "own-2"})

    def test_explicit_browser_session_for_page_cdp_is_not_detached_as_foreign_tab(self):
        self.guard.request({"id": 1, "method": "Target.attachToBrowserTarget"})
        event = attached("browser", "browser-session")
        event["params"]["targetInfo"]["type"] = "browser"
        self.assertEqual(self.guard.response(event), [event])
        self.assertFalse(self.guard.rejected)
        self.guard.response({"id": 1, "result": {"sessionId": "browser-session"}})
        self.assertIn("browser-session", self.guard.sessions)
        self.assertFalse(self.created)
