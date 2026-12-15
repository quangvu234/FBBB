"""Worker cố tình không kết thúc khi nhận Dừng, dùng Chrome/SQLite tạm của test."""
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import json
import threading
from playwright.async_api import async_playwright
from fb_scraper.browser.relay import Registry, OBSERVER
from fb_scraper.browser.relay import collector_endpoint
from fb_scraper.storage import database as storage
from fb_scraper.storage.crawl_store import crawl_run, record_discovery
from fb_scraper.web.collection.control import lines
from fb_scraper.web.collection.worker import watch_stop

commands = lines(sys.stdin)
config = json.loads(next(commands))
folder = Path(config['_test_db']).parent
storage.DATA, storage.DB_PATH = folder, Path(config['_test_db'])
storage.IMG_DIR, storage.JSONL_PATH = folder / 'images', folder / 'posts.jsonl'


async def main():
    token = OBSERVER.set(Registry(config['_resource_state']).observe)
    db = storage.init_db()
    with crawl_run(db, {'job_id': config['job_id']}) as run:
        async with async_playwright() as playwright:
            async with collector_endpoint(config['_test_cdp']) as endpoint:
                browser = await playwright.chromium.connect_over_cdp(endpoint, no_defaults=True)
                page = await browser.contexts[0].new_page()
                await page.goto('data:text/html,<h1>Owned crawl tab</h1>')
                post = {'post_id': 'committed-before-stop', 'text': 'Committed before stopping the worker'}
                storage.save_post(db, post)
                record_discovery(db, {'name': 'kw:fixture', 'url': 'https://www.facebook.com/search/posts?q=fixture'}, post, 'saved')
                print('READY_TO_STOP', flush=True)
                if config.get('_test_cleanup_hang'):
                    task = asyncio.current_task()
                    threading.Thread(target=watch_stop, args=(asyncio.get_running_loop(), task, commands), daemon=True).start()
                    try:
                        await asyncio.Event().wait()
                    finally:
                        print('ENTERED_STUCK_CLEANUP', flush=True)
                        await asyncio.Event().wait()
                else:
                    await asyncio.Event().wait()  # Cố tình không đọc/yêu cầu hủy.
    db.close()
    OBSERVER.reset(token)


asyncio.run(main())
