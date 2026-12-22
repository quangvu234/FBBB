"""Kết nối trình duyệt và kiểm tra đúng hồ sơ trước khi thu thập."""

import argparse
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from playwright.async_api import TimeoutError as BrowserTimeout
from playwright.async_api import async_playwright

from fb_scraper.browser.launcher import ensure_local_chrome, open_chrome
from fb_scraper.browser.relay import collector_endpoint
from fb_scraper.browser.settings import (
    chrome_user_data_dir,
    connection_help,
    get_cdp_url,
    profile_directory,
    use_local_browser,
    use_system_chrome,
)

PROFILE_PATH_JS = "() => document.getElementById('profile_path')?.textContent.trim() || ''"


async def verify_profile(page):
    """Đọc đường dẫn ở chrome://version rồi so với hồ sơ mà project yêu cầu."""
    expected_path = chrome_user_data_dir() / profile_directory()
    expected_path = expected_path.resolve()
    actual_path_text = ""

    # Trang chrome://version có thể cần một khoảng ngắn để hiển thị thông tin.
    for attempt in range(30):
        actual_path_text = await page.evaluate(PROFILE_PATH_JS)
        if actual_path_text:
            break
        await asyncio.sleep(0.1)

    profile_matches = False
    if actual_path_text:
        actual_path = Path(actual_path_text).resolve()
        profile_matches = actual_path == expected_path

    if not profile_matches:
        displayed_path = actual_path_text
        if not displayed_path:
            displayed_path = "không xác định"

        message = (
            f"Chrome kết nối không dùng hồ sơ yêu cầu: {expected_path}. "
            f"Hồ sơ thực tế: {displayed_path}. " + connection_help()
        )
        raise RuntimeError(message)


@asynccontextmanager
async def browser_context(*, isolated=True):
    """Cấp context Chrome cho phần thu thập.

    Code trước yield: kết nối và kiểm tra hồ sơ.
    Code sau yield: rời kết nối Playwright, giữ Chrome của người dùng đang mở.
    """
    async with async_playwright() as playwright:
        if use_local_browser():
            # Việc mở Chrome có chờ đợi. to_thread giúp không chặn các tác vụ async khác.
            endpoint = await asyncio.to_thread(ensure_local_chrome)
        else:
            endpoint = get_cdp_url()

        async with collector_endpoint(endpoint, enabled=isolated) as scoped_endpoint:
            try:
                settings = {"timeout": 20000 if use_local_browser() else 120000}
                if isolated:
                    settings["no_defaults"] = True
                browser = await playwright.chromium.connect_over_cdp(scoped_endpoint, **settings)
            except BrowserTimeout as error:
                raise RuntimeError(
                    "Chrome chưa phản hồi đầy đủ khi kết nối CDP. Một tab có thể đang bị treo dù cổng Chrome vẫn mở. "
                    "Đóng và mở lại cửa sổ Chrome của project rồi thử lượt mới; không cần xóa hồ sơ đăng nhập."
                ) from error
            except Exception as error:
                help_text = (
                    connection_help()
                    if use_system_chrome() or use_local_browser()
                    else "Kiểm tra BROWSER_CDP_URL và Chrome CDP đang mở."
                )
                raise RuntimeError("Không kết nối được Chrome. " + help_text) from error

            if not browser.contexts:
                raise RuntimeError("Chrome không có browser context có thể sử dụng.")

            context = browser.contexts[0]
            if use_system_chrome() or use_local_browser():
                diagnostic_page = await context.new_page()
                try:
                    await diagnostic_page.goto("chrome://version", wait_until="domcontentloaded")
                    await verify_profile(diagnostic_page)
                finally:
                    await diagnostic_page.close()

            yield context
            # Playwright ngắt kết nối; không đóng Chrome của người dùng.


def run_cli(argv=None):
    parser = argparse.ArgumentParser(description="Mở Chrome theo cùng cấu hình .env của collector.")
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args(argv)
    if not args.open:
        parser.print_help()
    else:
        try:
            open_chrome()
        except (OSError, ValueError, RuntimeError) as exc:
            parser.exit(1, f"LỖI: {exc}\n")
