"""Pipe mở thật: Browser Use nạp DLL native và nút Dừng vẫn hoạt động trên Windows."""
import importlib.util
import io
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
import unittest

from fb_scraper.web.collection.control import lines


class ControlInputTests(unittest.TestCase):
    def test_text_stream_without_native_pipe_falls_back_to_line_iterator(self):
        self.assertEqual(list(lines(io.StringIO('việc làm\nstop\n'))), ['việc làm\n', 'stop\n'])


@unittest.skipUnless(os.name == "nt", "Kiểm thử Windows pipe")
class WorkerControlPipeTests(unittest.TestCase):
    def start(self, name="browser_use_worker_pipe.py"):
        fixture = Path(__file__).parent / "fixtures" / name
        process = subprocess.Popen([sys.executable, "-X", "utf8", "-u", "-B", str(fixture)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        output = queue.Queue()
        def read():
            for line in process.stdout:
                output.put(line.decode("utf-8", errors="replace").rstrip())
            output.put(None)
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        def cleanup():
            if not process.stdin.closed:
                process.stdin.close()
            if process.poll() is None:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    process.wait(timeout=5)
            reader.join(timeout=2)
            process.stdout.close()
        self.addCleanup(cleanup)
        return process, output

    def await_marker(self, output, marker, *, timeout=35):
        deadline, seen = time.monotonic() + timeout, []
        while time.monotonic() < deadline:
            try:
                line = output.get(timeout=max(.01, deadline - time.monotonic()))
            except queue.Empty:
                self.fail("Worker bị treo khi pipe vẫn mở: " + "\n".join(seen))
            self.assertIsNotNone(line, "Worker kết thúc sớm: " + "\n".join(seen))
            seen.append(line)
            if line == marker:
                return
        self.fail("Không nhận được " + marker)

    @unittest.skipUnless(importlib.util.find_spec("browser_use") and importlib.util.find_spec("scipy"),
                         "Cần Browser Use và thư viện native để tái hiện")
    def test_watchdogs_and_scipy_load_with_open_pipe_then_stop_without_eof(self):
        process, output = self.start()
        process.stdin.write(json.dumps({"native": True, "wait_stop": True}).encode() + b"\n")
        process.stdin.flush()
        self.await_marker(output, "PIPE_NATIVE_READY")
        self.assertFalse(process.stdin.closed)
        process.stdin.write(b"stop\n")
        process.stdin.flush()
        self.await_marker(output, "PIPE_STOPPED", timeout=5)
        self.assertEqual(process.wait(timeout=5), 0, "Must finish before control pipe EOF")

    def test_config_and_immediate_stop_share_one_pipe_write(self):
        process, output = self.start()
        data = {"control_only": True, "keyword": "việc làm tại nhà"}
        process.stdin.write(json.dumps(data, ensure_ascii=False).encode("utf-8") + b"\nstop\n")
        process.stdin.flush()
        self.await_marker(output, "PIPE_STOPPED", timeout=5)
        self.assertEqual(process.wait(timeout=5), 0)

    def test_fragmented_unicode_config_and_eof_after_stop(self):
        process, output = self.start()
        data = json.dumps({"control_only": True, "keyword": "việc làm tại nhà"}, ensure_ascii=False).encode("utf-8") + b"\nstop"
        index = data.index("ệ".encode("utf-8")) + 1
        for part in (data[:index], data[index:]):
            process.stdin.write(part)
            process.stdin.flush()
            time.sleep(.05)
        process.stdin.close()
        self.await_marker(output, "PIPE_STOPPED", timeout=5)
        self.assertEqual(process.wait(timeout=5), 0)

    @unittest.skipUnless(importlib.util.find_spec("browser_use"), "Cần Browser Use và Chrome")
    def test_complete_collection_worker_with_real_sdk_and_open_control_pipe(self):
        from fb_scraper.browser.launcher import find_chrome
        try:
            find_chrome()
        except RuntimeError as error:
            self.skipTest(str(error))
        process, output = self.start("browser_use_collection_worker.py")
        config = {"plan": [{"kind": "keyword", "value": "việc làm"}],
                  "options": {"max_posts": 1, "max_comments": 0, "ocr": False},
                  "crawler": "browser_use", "browser_use_model": "fake-model",
                  "browser_use_max_steps": 3, "analysis_mode": "none"}
        process.stdin.write(json.dumps(config, ensure_ascii=False).encode("utf-8") + b"\n")
        process.stdin.flush()
        self.await_marker(output, "BROWSER_WORKER_DONE:0:1", timeout=45)
        self.assertFalse(process.stdin.closed, "Collection must finish with control pipe still open")
        code = process.wait(timeout=5)
        self.assertEqual(code, 0, "\n".join(value for value in list(output.queue) if value))
