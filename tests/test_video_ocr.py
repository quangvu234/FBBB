"""Kiểm tra OCR video ngoại tuyến, không tải model hoặc thay đổi kho dữ liệu."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from fb_scraper.common.ocr import OCREngine
from fb_scraper.media import engine, store, worker
from fb_scraper.storage import database as storage
from fb_scraper.web.collection.schedules import _saved_options
from fb_scraper.web.collection.sources import RunRequest, worker_config


class VideoOCRTest(unittest.TestCase):
    def test_windows_restores_idle_policy_on_error(self):
        with patch("ctypes.windll", create=True) as api, patch.object(worker.sys, "platform", "win32"):
            set_state = api.kernel32.SetThreadExecutionState
            set_state.return_value = 0x80000000
            with self.assertRaises(InterruptedError), worker.processing_awake():
                raise InterruptedError
            self.assertEqual(set_state.call_args_list, [call(0x80000001), call(0x80000000)])

    @patch("fb_scraper.media.frame_sampling.extract", return_value=([], {}))
    @patch("fb_scraper.common.ocr.OCREngine")
    def test_empty_selection_skips_model(self, reader, extract):
        segments, meta = engine.scan_frames(None, None, {}, {}, Mock())
        self.assertEqual(segments, [])
        self.assertEqual(meta["frames"], [])
        reader.assert_not_called()

    def test_profiles_and_validation(self):
        balanced = store.config_options({"frame_ocr": True})
        detailed = store.config_options({"frame_ocr": True, "frame_ocr_mode": "detailed"})
        self.assertEqual(balanced["frame_interval_s"], 30)
        self.assertEqual(detailed["frame_interval_s"], 10)
        self.assertNotIn("frame_ocr_mode", detailed)
        self.assertEqual(store.config_options({}), store.config_options({"frame_ocr_mode": "detailed"}))
        for invalid in (None, True, "other", []):
            with self.subTest(mode=invalid), self.assertRaises(ValueError):
                store.config_options({"frame_ocr_mode": invalid})

    def test_schedule_and_collection(self):
        old = _saved_options('{"video_text":true,"video_frame_ocr":true}')
        self.assertEqual(worker_config(old, [])["video_ocr_mode"], "detailed")
        current = RunRequest(sources="test", video_frame_ocr=True, video_text=True, analysis_mode="none")
        self.assertEqual(worker_config(current, [])["video_ocr_mode"], "balanced")
        self.assertEqual(_saved_options(current.model_dump_json()).video_ocr_mode, "balanced")

    def test_video_preview_only_runs_once(self):
        import numpy as np

        ocr = OCREngine.__new__(OCREngine)
        ocr.langs, ocr.min_conf = ("vi", "en"), 0.35
        ocr.reader = Mock()
        ocr.reader.readtext.return_value = [([[0, 0], [240, 0], [240, 120], [0, 120]], "Chữ", 0.8)]
        ocr._load = Mock(return_value=np.zeros((960, 480, 3), dtype=np.uint8))
        result = ocr.read(__file__, video_preview=True)
        self.assertEqual(ocr.reader.readtext.call_count, 1)
        self.assertEqual(result["regions"][0]["bbox"], [0, 0, 0.5, 0.125])
        ocr.reader.reset_mock()
        ocr.read(__file__)
        self.assertEqual(ocr.reader.readtext.call_count, 2)
        self.assertEqual(ocr._video_preview(np.zeros((720, 1280, 3), dtype=np.uint8)).shape,
                         (540, 960, 3))

    @patch("fb_scraper.media.frame_sampling.extract")
    @patch("fb_scraper.common.ocr.OCREngine")
    def test_old_runs_and_frame_timestamps(self, reader, extract):
        frame = {"file_path": "frame.jpg", "frame_index": 0, "timestamp_ms": 2345}
        extract.return_value = ([frame], {})
        reader.return_value.read.return_value = {"status": "ok", "text": "Chữ"}
        for config, preview in (({}, False), ({"frame_ocr_mode": "balanced"}, True)):
            segments, meta = engine.scan_frames(None, None, config, {}, Mock())
            self.assertEqual(reader.return_value.read.call_args.kwargs["video_preview"], preview)
            self.assertEqual(segments[0]["start_ms"], 2345)
            self.assertEqual(meta["frame_ocr_mode"], "balanced" if preview else "detailed")
        reader.return_value.read.return_value = {"status": "error"}
        with self.assertRaises(RuntimeError):
            engine.scan_frames(None, None, {}, {}, Mock())

    def test_switching_mode_does_not_reuse_obsolete_evidence(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(
            storage, DATA=root, IMG_DIR=root / "images", DB_PATH=root / "test.db"
        ))
        media_id = store.ingest(io.BytesIO(b"test"), 4, "test.mp4")["media_id"]
        for mode in ("balanced", "detailed", "balanced"):
            options = {"frame_ocr": True, "frame_ocr_mode": mode}
            task = store.enqueue(media_id, options)
            self.assertTrue(task["created"])
            with store.connect() as db, db:
                db.execute("UPDATE media_processing_runs SET status='completed' WHERE id=?",
                           (task["run_id"],))
            self.assertTrue(store.enqueue(media_id, options)["cached"])
