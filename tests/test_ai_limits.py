"""Kiểm tra giới hạn do người dùng chọn với cấu hình và SQLite tạm."""

import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fb_scraper.analysis.ai import client, config, profiles, service
from fb_scraper.storage import database as storage


class InputLimitsTest(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(
            storage, DATA=root, IMG_DIR=root / "images", DB_PATH=root / "test.db"
        ))

    def test_limits_saved_and_validated(self):
        limits = {"max_input_chars": 150000, "comment_sentiment_max_comments": 1001}
        profile = profiles.upsert({
            "name": "Test", "provider": "freellmapi", "model": "auto", **limits,
        })
        saved = config.public(profile["saved_id"])
        for key, expected in limits.items():
            self.assertEqual(saved[key], expected)
            for invalid in (0, -1, 1.5, True, "500", None):
                with self.subTest(key=key, value=invalid), self.assertRaises(ValueError):
                    config.validated({key: invalid}, {}, "freellmapi")

    def test_pasted_text_and_title_use_character_budget(self):
        text = "ệ" * 70000 + " test+tag@example.org"
        settings = {**config.DEFAULTS, "max_input_chars": len(text), "search_shadow": False}
        full = service.prepare({"text": text}, settings)
        self.assertFalse(full["truncated"])
        self.assertEqual(full["segments"][0]["text"], "ệ" * 70000 + " [EMAIL]")
        settings["max_input_chars"] = 3
        short = service.prepare({"text": text, "title": "abcdef"}, settings)
        self.assertTrue(short["truncated"])
        self.assertEqual(short["characters"], 3)
        self.assertEqual(short["title_context"]["title_text"], "abc")

    def test_comment_count_budget_and_model_response(self):
        with closing(storage.init_db()) as db, db:
            db.execute("INSERT INTO sources(source_type,source_label) VALUES('dataset','Test')")
            db.execute("INSERT INTO posts(source_id,post_key,content) VALUES(1,'post','Test')")
            db.executemany(
                "INSERT INTO comments(post_id,comment_key,content) VALUES(1,?,'abc')",
                [(str(i),) for i in range(1002)],
            )
        settings = {**config.DEFAULTS, "comment_sentiment_max_comments": 1001,
                    "max_input_chars": 50000, "search_shadow": False, "audit_calls": False}
        payload = {"post_id": 1}
        small = service.prepare(payload, {**settings, "max_input_chars": 12})
        self.assertEqual(len(small["comment_sentiment_input"]["selected"]), 2)
        prepared = service.prepare(payload, settings)
        selected = prepared["comment_sentiment_input"]["selected"]
        self.assertEqual(len(selected), 1001)
        self.assertEqual(selected[-1]["id"], "c1001")
        value = {
            "post_id": 1, "summary": "Test", "confidence": 95, "scope": "unclear",
            "missing_context": False, "targets": [], "findings": [], "claims_to_verify": [],
            "limitations": [], "reviewer_questions": [],
            "title_analysis": {
                **prepared["title_context"], "sentiment": "neutral",
                "body_support": "not_applicable", "explanation": "",
                "evidence": None, "body_evidence": [],
            },
            "comment_tones": [
                {"id": row["id"], "sentiment": "neutral", "aligned_with": None, "threat": False}
                for row in selected
            ],
        }
        choice = {"finish_reason": "stop", "message": {"content": json.dumps(value)}}
        with patch.object(client, "request", return_value={"choices": [choice]}) as mock:
            response = client.analyze(settings, prepared["segments"], context=prepared)
        sent = json.loads(mock.call_args.args[2]["messages"][1]["content"])
        self.assertEqual(len(sent["comments"]), 1001)
        self.assertEqual(response["result"]["comment_sentiment"]["analyzed"], 1001)
