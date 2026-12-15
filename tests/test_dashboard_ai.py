"""Cảnh báo AI dùng lịch sử đã lưu, không suy luận hay ghi nhãn khi xem thống kê."""
import csv
import json
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from fb_scraper.analysis.ai import client
from fb_scraper.browser.launcher import find_chrome
from fb_scraper.storage import database as storage
from fb_scraper.web.dashboard.service import dashboard
from fb_scraper.web.server import AppServer
from tests.persistence_fixtures import PersistenceFixture
from tests.test_web import FakeJobs


def assessment(db, post_id, label="scam", evidence=True):
    result = {"intent": "recruitment", "suggested_label": label,
              "reason": "Có yêu cầu nạp tiền trước khi làm việc.",
              "evidence": [{"source_id": "post", "quote": "Nạp tiền để nhận hoa hồng."}] if evidence else [],
              "missing_information": ["Cần kiểm tra đơn vị tuyển dụng."]}
    with db:
        db.execute("""INSERT INTO groq_assessments(post_id,data_version,created_at,requested_model,model,
            prompt_version,prompt_hash,input_hash,cache_key,config_snapshot,input_snapshot,result,usage)
            SELECT id,data_version,'2026-12-09','auto:scam-deep','test-model','test','hash','input','cache',
            '{}','{}',?,'{}' FROM posts WHERE id=?""", (json.dumps(result), post_id))


class DashboardAITests(PersistenceFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.ids = [storage.save_post(self.db, {"post_id": "ai-" + str(n), "text": "Nạp tiền để nhận hoa hồng."})
                    for n in range(4)]
        self.provider = self.enterContext(patch.object(client, "analyze", side_effect=AssertionError("No AI calls")))

    def report(self, **params):
        return dashboard({"period": ["all"], **params})

    def test_ai_counts_and_warnings_are_read_only_and_latest_only(self):
        assessment(self.db, self.ids[0])
        assessment(self.db, self.ids[0])
        assessment(self.db, self.ids[1], "legit", False)
        assessment(self.db, self.ids[2], "uncertain")
        before = self.db.total_changes
        report = self.report()
        m = report["metrics"]
        self.assertEqual([m[k] for k in ("posts", "analyzed", "ai_analyzed", "ai_scam", "ai_legit",
                                        "ai_uncertain", "ai_missing_evidence", "unassessed", "flagged")],
                         [4, 3, 3, 1, 1, 1, 1, 1, 1])
        alert, = report["alerts"]
        self.assertEqual(alert["warning_methods"], ["ai"])
        self.assertEqual(alert["ai_quote"], "Nạp tiền để nhận hoa hồng.")
        self.assertEqual(alert["ai_evidence_count"], 1)
        self.assertEqual(self.db.total_changes, before)
        self.assertEqual(self.db.execute("SELECT count(*) FROM labels").fetchone()[0], 0)
        self.provider.assert_not_called()
        assessment(self.db, self.ids[0], "legit")
        self.assertEqual(self.report()["metrics"]["flagged"], 0)
        self.assertEqual(self.report()["alerts"], [])


    def test_content_change_excludes_stale_ai_until_new_assessment(self):
        identity = self.ids[0]
        assessment(self.db, identity)
        storage.save_post(self.db, {"post_id": "ai-0", "text": "Bài đã cập nhật."})
        m = self.report()["metrics"]
        self.assertEqual((m["ai_stale"], m["ai_analyzed"], m["flagged"], m["unassessed"]), (1, 0, 0, 4))
        self.assertEqual(self.report()["alerts"], [])
        assessment(self.db, identity)
        self.assertEqual(self.report()["metrics"]["ai_stale"], 0)
        self.assertEqual(self.report()["metrics"]["flagged"], 1)

    def test_all_three_groups_have_independent_previews_and_ignore_stale_or_superseded_results(self):
        saved = {}
        for label, count in (("scam", 12), ("uncertain", 8), ("legit", 6)):
            saved[label] = []
            for number in range(count):
                identity = storage.save_post(self.db, {"post_id": f"{label}-{number}", "text": "Nội dung mẫu"})
                saved[label].append(identity)
                assessment(self.db, identity, label)
        assessment(self.db, saved["scam"][0], "legit")
        storage.save_post(self.db, {"post_id": "uncertain-0", "text": "Nội dung đã thay đổi"})
        changes = self.db.total_changes
        groups = self.report()["assessment_groups"]
        self.assertEqual([group["level"] for group in groups], ["HIGH", "MEDIUM", "LOW"])
        self.assertEqual([group["total"] for group in groups], [11, 7, 7])
        self.assertEqual([len(group["items"]) for group in groups], [5, 5, 5])
        identities = [item["post_id"] for group in groups for item in group["items"]]
        self.assertEqual(len(identities), len(set(identities)))
        self.assertNotIn(saved["uncertain"][0], identities)
        for group in groups:
            self.assertTrue(all(item["ai_label"] == group["label"] for item in group["items"]))
        self.assertEqual(self.db.total_changes, changes)
        self.provider.assert_not_called()


    def test_ai_obeys_source_keyword_and_date_without_duplicate_hits(self):
        identity = self.ids[0]
        with self.db:
            self.db.execute("INSERT INTO sources(id,source_type,source_label) VALUES(10,'group','A'),(11,'group','B')")
            self.db.execute("UPDATE posts SET source_id=10,collected_at='2026-12-08T17:00:00Z' WHERE id=?", (identity,))
            run = self.db.execute("INSERT INTO crawl_runs(started_at,config,status) VALUES('2026-12-09','{}','completed')").lastrowid
            self.db.execute("""INSERT INTO post_hits(run_id,post_id,found_at,discovery_key,keyword_snapshot)
                            VALUES(?,?,'2026-12-09','kw:abc','ABC')""", (run, identity))
        assessment(self.db, identity)
        params = {"origin": ["kw:abc"], "period": ["custom"], "from": ["2026-12-09"], "to": ["2026-12-09"]}
        self.assertEqual(self.report(**params)["metrics"]["ai_scam"], 1)
        self.assertEqual(self.report(origin=["s:11"])["metrics"]["ai_scam"], 0)
        self.assertEqual(self.report(**{**params, "from": ["2026-12-08"], "to": ["2026-12-08"]})["alerts"], [])
        self.assertEqual(self.report(**params)["assessment_groups"][0]["total"], 1)
        self.assertTrue(all(group["total"] == 0 for group in self.report(origin=["s:11"])["assessment_groups"]))


class DashboardAIUITests(PersistenceFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            chrome = find_chrome()
        except RuntimeError as error:
            raise unittest.SkipTest(str(error))
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch(executable_path=str(chrome), headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        super().setUp()
        self.db = storage.init_db()
        self.addCleanup(self.db.close)
        self.identity = storage.save_post(self.db, {"post_id": "ai-ui", "text": "Nạp tiền để nhận hoa hồng."})
        assessment(self.db, self.identity)
        self.provider = self.enterContext(patch.object(client, "request", side_effect=AssertionError("No AI calls")))
        self.enterContext(patch.object(AppServer, "browser_ready", return_value=False))
        self.server = AppServer(("127.0.0.1", 0), FakeJobs())
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.page = self.browser.new_page(viewport={"width": 1440, "height": 1000})
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))

    def test_dashboard_ai_only_warning_opens_saved_evidence_without_inference(self):
        self.page.goto(self.base + "/dashboard?period=all")
        expect(self.page.locator(".metric-value").nth(2)).to_have_text("1")
        expect(self.page.locator("#ai-summary")).to_contain_text("Có dấu hiệu lừa đảo")
        expect(self.page.locator("#dashboard-alert-list")).to_contain_text("Nạp tiền để nhận hoa hồng.")
        expect(self.page.locator("#risk-note")).to_contain_text("0 bài chưa có kết quả AI")
        target = self.data / "ui-preview/dashboard-ai.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        self.page.screenshot(path=str(target), full_page=True)
        with self.page.expect_download() as event:
            self.page.locator("#export-report").click()
        with event.value.path().open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertIn(["Thống kê", "Bài gắn cờ", "1", ""], rows)
        self.assertIn(["Thống kê", "Bài đã phân tích", "1", ""], rows)
        self.page.locator(".dash-alert-title").click()
        expect(self.page.get_by_role("tab", name="Phân tích AI", exact=True)).to_have_attribute("aria-selected", "true")
        expect(self.page.locator(".ai-inline-result .ai-quote")).to_contain_text("Nạp tiền để nhận hoa hồng.")
        expect(self.page.locator(".ai-inline-result")).to_contain_text("Nội dung bài viết · post")
        expect(self.page.locator(".ai-inline-result")).to_contain_text("Cần kiểm tra đơn vị tuyển dụng.")
        self.provider.assert_not_called()
        self.assertEqual(self.errors, [])


    def test_old_empty_evidence_and_html_are_displayed_honestly_as_text(self):
        assessment(self.db, self.identity, "uncertain", False)
        with self.db:
            self.db.execute("""UPDATE groq_assessments SET result=json_set(result,'$.reason',?) WHERE id=(
                            SELECT max(id) FROM groq_assessments)""", ("<img src=x onerror=alert(1)>",))
        self.page.goto(self.base + "/posts?post=ai-ui")
        expect(self.page.locator(".ai-inline-result")).to_contain_text("AI chưa cung cấp trích dẫn")
        expect(self.page.locator(".ai-inline-result")).to_contain_text("<img src=x onerror=alert(1)>")
        expect(self.page.locator(".ai-inline-result img")).to_have_count(0)
        self.provider.assert_not_called()
        self.assertEqual(self.errors, [])

    def test_dashboard_shows_all_levels_filters_and_opens_uncertain_evidence_on_mobile(self):
        for label in ("uncertain", "legit"):
            identity = storage.save_post(self.db, {"post_id": label, "text": "Nạp tiền để nhận hoa hồng."})
            assessment(self.db, identity, label)
        self.page.goto(self.base + "/dashboard?period=all")
        expect(self.page.locator(".dash-result-group")).to_have_count(3)
        for level in ("HIGH", "MEDIUM", "LOW"):
            expect(self.page.locator(f'.dash-result-group[data-level="{level}"] .dash-group-count')).to_have_text("1")
            expect(self.page.locator(f'.dash-result-group[data-level="{level}"] .dash-alert')).to_have_count(1)
        self.page.locator('button[data-level="MEDIUM"]').click()
        expect(self.page.locator(".dash-result-group")).to_have_count(1)
        expect(self.page.locator('.dash-result-group[data-level="MEDIUM"]')).to_be_visible()
        expect(self.page.locator('button[data-level="MEDIUM"]')).to_have_attribute("aria-pressed", "true")
        self.page.set_viewport_size({"width": 390, "height": 844})
        self.assertLessEqual(self.page.evaluate("document.documentElement.scrollWidth"), 390)
        self.page.locator(".dash-alert-title").click()
        expect(self.page.locator(".ai-inline-result")).to_contain_text("Chưa đủ thông tin")
        expect(self.page.locator(".ai-inline-result .ai-quote")).to_contain_text("Nạp tiền để nhận hoa hồng.")
        self.provider.assert_not_called()
        self.assertEqual(self.errors, [])

    def test_group_view_all_keeps_date_and_source_and_includes_posts_beyond_preview(self):
        source_id = self.db.execute("SELECT source_id FROM posts WHERE id=?", (self.identity,)).fetchone()[0]
        for number in range(8):
            identity = storage.save_post(self.db, {"post_id": f"legit-{number}", "text": "Nội dung hợp lệ"})
            with self.db:
                self.db.execute("UPDATE posts SET collected_at='2026-12-09T01:00:00Z',source_id=? WHERE id=?", (source_id, identity))
            assessment(self.db, identity, "legit")
        self.page.goto(self.base + f"/dashboard?period=custom&from=2026-12-09&to=2026-12-09&origin=s:{source_id}")
        group = self.page.locator('.dash-result-group[data-level="LOW"]')
        expect(group.locator(".dash-group-count")).to_have_text("8")
        expect(group.locator(".dash-alert")).to_have_count(5)
        link = group.locator(".dash-group-more")
        href = link.get_attribute("href")
        for value in ("level=legit", "period=custom", "from=2026-12-09", "to=2026-12-09", f"origin=s%3A{source_id}"):
            self.assertIn(value, href)
        link.click()
        expect(self.page.locator("#result-count")).to_have_text("8")
        expect(self.page.locator("#level-filter")).to_have_value("legit")
        expect(self.page.locator(".post-row")).to_have_count(8)
        self.provider.assert_not_called()
        self.assertEqual(self.errors, [])
