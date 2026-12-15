"""Nạp watchdog thật trong worker có pipe điều khiển mở; không gọi Chrome/AI."""
import asyncio
import faulthandler
import json
from pathlib import Path
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fb_scraper.web.collection.worker import watch_stop
from fb_scraper.web.collection.control import lines


async def main():
    commands = lines(sys.stdin)
    options = json.loads(next(commands))
    if options.get("control_only"):
        assert options["keyword"] == "việc làm tại nhà"
        print("PIPE_CONFIG_OK", flush=True)
        assert next(commands).strip() == "stop"
        print("PIPE_STOPPED", flush=True)
        return
    task = asyncio.current_task()
    threading.Thread(target=watch_stop, args=(asyncio.get_running_loop(), task, commands), daemon=True).start()
    # Cho watcher bắt đầu chờ pipe, giống worker thực tế.
    await asyncio.sleep(.1)
    print("PIPE_BEFORE_SDK", flush=True)
    from fb_scraper.browser_use.runtime import sdk
    _, Browser, _, _, _ = sdk()
    print("PIPE_BEFORE_WATCHDOGS", flush=True)
    browser = Browser(cdp_url="ws://127.0.0.1:1/test", is_local=False, use_cloud=False, keep_alive=True,
                      captcha_solver=False, auto_download_pdfs=False, accept_downloads=False)
    await browser.attach_all_watchdogs()
    print("PIPE_WATCHDOGS_READY", flush=True)
    if options.get("native"):
        import numpy
        import scipy.linalg
        print("PIPE_NATIVE_READY", flush=True)
    if options.get("wait_stop"):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            print("PIPE_STOPPED", flush=True)


faulthandler.dump_traceback_later(20)
try:
    asyncio.run(main())
except asyncio.CancelledError:
    print("PIPE_STOPPED", flush=True)
faulthandler.cancel_dump_traceback_later()
