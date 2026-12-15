"""Mở nguồn, kiểm tra nội dung đã tải và khởi động kết nối Browser Use có hạn chót."""
import asyncio
import json
from time import monotonic
from fb_scraper.browser_use.extraction import REVEAL_LINKS_JS, ROOT_JS
from fb_scraper.common.urls import POST_URL_JS, is_login_url
from fb_scraper.browser_use.model import GatewayUnavailable
from fb_scraper.browser_use.scope import allowed
from fb_scraper.common.page_actions import open_page, navigation_error_code


READY_JS = """() => {__ROOT__ const isPost=__POST__;
 const text=(root.innerText||'').trim();
 const loadingOnly=/^(?:Đang tải|Loading)[.\\s…]*$/i.test(text)||!text;
 const links=[...root.querySelectorAll('a[href]')].some(a=>visible(a)&&isPost(a.href));
 const content=[...root.querySelectorAll('[data-ad-preview="message"],[data-ad-comet-preview="message"],[role="article"],article')]
   .some(n=>visible(n)&&n.innerText.trim().length>=20&&!/^(Đang tải|Loading)[.\\s…]*$/i.test(n.innerText.trim()));
 const empty=text.split('\\n').some(s=>/^(?:Không tìm thấy kết quả|Không có kết quả|No results found|No posts yet)[.!\\s]*$/i.test(s.trim()));
 const blocked=/Bạn hiện không xem được nội dung này|This content isn't available|This content is not available/i.test(text);
 const imagePost=isPost(location.href)&&[...root.querySelectorAll('img')].some(n=>visible(n)&&n.naturalWidth>=200&&n.naturalHeight>=200);
 return {url:location.href,ready:!loadingOnly&&(links||content||imagePost||empty),blocked,
   login:Boolean(document.querySelector('#login_form,form[action*="login"]'))};
}""".replace("__POST__", POST_URL_JS).replace("__ROOT__", ROOT_JS)


class PageNotReady(GatewayUnavailable):
    pass


async def wait(page, emit, *, timeout=20):
    deadline = monotonic() + timeout
    announced = False
    while True:
        try:
            async with asyncio.timeout(5):
                await page.evaluate(REVEAL_LINKS_JS)
                state = await page.evaluate(READY_JS)
        except TimeoutError:
            raise PageNotReady('Chrome không phản hồi khi kiểm tra nội dung Facebook. Chưa gọi AI; kiểm tra tab rồi thử lại.') from None
        if isinstance(state, str):
            state = json.loads(state)
        if state.get("login") or is_login_url(state.get("url", "")):
            raise PageNotReady("Facebook yêu cầu đăng nhập/xác minh. Chưa gửi nội dung sang AI.")
        if state.get("blocked"):
            raise PageNotReady("Facebook chưa cho xem nội dung này. Chưa gửi nội dung sang AI.")
        if state.get("ready"):
            return state
        if monotonic() >= deadline:
            raise PageNotReady(f"Facebook vẫn đang tải/chưa có nội dung sau {timeout:g} giây. Đã dừng trước lượt AI tiếp theo; kiểm tra tab Facebook rồi thử lại.")
        if not announced:
            emit(type="browser_use", label="Browser Use: đang chờ Facebook tải nội dung · chưa gọi model…")
            announced = True
        await asyncio.sleep(0.5)


SOURCE_SELECTOR = '[role="main"],main,[role="dialog"],article,#login_form,form[action*="login"]'


class BrowserStartupError(GatewayUnavailable):
    pass


async def open_source(page, url, emit):
    """Mở Facebook bằng Playwright trước khi SDK/AI tham gia điều hướng."""
    if not allowed(url) or url == "about:blank":
        raise BrowserStartupError("Nguồn thu thập phải là URL Facebook.")
    emit(type="browser_use", label="Browser Use: đang mở nguồn trong tab Chrome · tối đa 2 lượt, 30s/lượt · chưa gọi AI…")
    try:
        if hasattr(page, 'bring_to_front'):
            await page.bring_to_front()
        await open_page(page, url, timeout=30000, ready_timeout=5000, attempts=2, ready_selector=SOURCE_SELECTOR)
    except Exception as error:
        code = navigation_error_code(error)
        if code:
            raise BrowserStartupError(f'Chrome không kết nối được Facebook ({code}). Chưa gọi AI; kiểm tra mạng, VPN/proxy trong Chrome rồi thử lại.') from error
        raise BrowserStartupError("Không mở được nguồn Facebook. Chưa gọi AI; kiểm tra cửa sổ Chrome và kết nối mạng.") from error
    if is_login_url(page.url):
        raise BrowserStartupError("Facebook yêu cầu đăng nhập/xác minh. Chưa gọi AI; hoàn tất đăng nhập trong Chrome rồi thử lại.")
    if not allowed(page.url) or page.url == "about:blank":
        raise BrowserStartupError("Tab thu thập chưa mở đúng Facebook. Chưa gọi AI; kiểm tra chuyển hướng của trang.")
    emit(type="browser_use", label="Browser Use: đã mở nguồn Facebook, đang chuẩn bị agent…")
    return page.url


def _consume(task):
    if not task.cancelled():
        task.exception()


async def connect(browser, emit, *, abort=None, timeout=15):
    emit(type="browser_use", label=f"Browser Use: đang kết nối tab crawl với Chrome · tối đa {timeout}s · chưa gọi AI…")
    task = asyncio.create_task(browser.start())
    try:
        done, _ = await asyncio.wait({task}, timeout=timeout)
        if done:
            try:
                task.result()
            except Exception as error:
                raise BrowserStartupError("Không khởi động được kết nối Browser Use với Chrome. Chưa gọi AI; kiểm tra Chrome rồi thử lượt mới.") from error
            emit(type="browser_use", label="Browser Use: đã kết nối Chrome, chuẩn bị mở nguồn…")
            return
        raise BrowserStartupError(
            f"Browser Use chưa khởi động được kết nối Chrome sau {timeout}s. Chưa gọi AI. "
            "Kiểm tra Chrome còn phản hồi rồi thử lượt mới; dữ liệu đã lưu được giữ."
        )
    finally:
        if not task.done():
            # SDK 0.13.11 tự nối lại khi mất WebSocket; không nối lại trong lúc hủy khởi động.
            if hasattr(browser, "_intentional_stop"):
                browser._intentional_stop = True
            task.cancel()
            if abort:
                await abort()
            # wait_for(task) có thể tiếp tục chờ SDK hủy. wait() giữ đúng hạn chót của adapter.
            await asyncio.wait({task}, timeout=1)
        task.add_done_callback(_consume)
