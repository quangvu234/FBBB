"""Hành động Browser Use điều khiển đúng tab Playwright và lưu bài ngay trên feed."""
import asyncio
import json

from fb_scraper.browser_use.capture import from_page, PublicUnavailable
from fb_scraper.browser_use.extraction import (
    PageView, observed_card, visible_cards, same_source, discover, StallGuard,
    ObservedPost, EXPAND_JS, SNAPSHOT_JS,
)
from fb_scraper.browser_use.scope import allowed
from fb_scraper.browser_use.startup import SOURCE_SELECTOR
from fb_scraper.common.page_actions import open_page
from fb_scraper.common.urls import canonical_post_url, make_post_id


class CollectionTools:
    def __init__(self, page, source, options, public, accept, emit, result):
        self.page, self.source, self.options, self.public = page, source, options, public
        self.accept, self.emit, self.Result = accept, emit, result
        self.captured, self.skipped = set(), set()
        self.stall = StallGuard()
        self.empty_batches = 0
        self.reads = 0
        self.last_skip = ''
        self.view = PageView(page)

    def announce(self, label):
        self.emit(type='browser_use', label=label)
        print(label, flush=True)

    async def front(self):
        if hasattr(self.page, 'bring_to_front'):
            await self.page.bring_to_front()

    def result(self, message, **kwargs):
        return self.Result(extracted_content=message, long_term_memory=message, **kwargs)

    async def save(self, post):
        if post['post_id'] not in self.captured:
            self.announce(f"Browser Use: đang lưu bài {len(self.captured) + 1}/{self.options.max_posts} và bổ sung bình luận/ảnh…")
            await self.accept(post)
            self.captured.add(post['post_id'])
            self.announce(f"Browser Use: đã thu thập {len(self.captured)}/{self.options.max_posts} bài")
        complete = len(self.captured) >= self.options.max_posts
        return self.result(f'Saved {len(self.captured)}/{self.options.max_posts} posts.',
                           is_done=complete, success=True if complete else None)

    def skip(self, url, reason):
        actual = canonical_post_url(url)
        if actual:
            self.skipped.add(make_post_id(actual, ''))
        self.last_skip = str(reason)
        self.announce('Browser Use · bỏ qua bài chưa xác minh: ' + self.last_skip)
        return self.result(f'Skipped unverifiable post: {reason}. Continue with other visible posts.')

    def register(self, tools):
        @tools.action('Navigate the dedicated crawl tab to a Facebook URL. Normally stay on the source feed and collect visible posts.', terminates_sequence=True)
        async def navigate(url: str, new_tab: bool = False):
            if not allowed(url) or url == 'about:blank':
                return self.result('Only Facebook source/post URLs may be opened.')
            await self.front()
            self.announce('Browser Use · điều hướng: ' + url)
            if not same_source(self.page.url, url):
                await open_page(self.page, url, timeout=30000, ready_timeout=5000, attempts=2, ready_selector=SOURCE_SELECTOR)
            await self.page.evaluate(EXPAND_JS)
            if canonical_post_url(self.page.url):
                try:
                    post = await from_page(self.view, self.public)
                except (PublicUnavailable, ValueError) as error:
                    return self.skip(url, str(error))
                if post:
                    return await self.save(post)
            return self.result('Page opened. On a source feed call collect_visible_posts. On a permalink use capture_post only if needed.')

        @tools.action('Read and save verified PUBLIC post cards currently visible in the source feed. Call this first and after scrolling. No need to open every permalink.')
        async def collect_visible_posts():
            self.reads += 1
            await self.front()
            self.announce('Browser Use · AI chọn đọc các bài đang hiển thị…')
            try:
                cards = await visible_cards(self.page, self.source)
            except ValueError as error:
                return self.result(str(error))
            previous = len(self.captured)
            candidates = 0
            for raw in cards:
                candidate = observed_card(raw, self.source, self.page.url)
                if not candidate:
                    continue
                candidates += 1
                original, fields, snapshot = candidate
                if original['post_id'] in self.captured | self.skipped:
                    continue
                try:
                    verified = await self.public.validate(fields, snapshot,
                        observed_public=bool(raw.get('public_post')), require_group_check=True)
                except ValueError as error:
                    self.skip(original['url'], str(error))
                    continue
                original.update(verified)
                result = await self.save(original)
                if result.is_done:
                    return result
                if self.options.all_comments or self.options.max_comments > 0 or self.options.ocr:
                    await self.front()
                    return self.result(f'Saved {len(self.captured)}/{self.options.max_posts}. '
                        'More visible cards may remain. Call collect_visible_posts again before scrolling.')
            await self.front()
            self.empty_batches = self.empty_batches + 1 if len(self.captured) == previous else 0
            message = (f'Saved {len(self.captured)}/{self.options.max_posts} posts. '
                       f'Observed {len(cards)} cards, skipped {len(self.skipped)} unverified posts. Scroll down, then collect_visible_posts again.')
            if not candidates:
                message += ' No parsed cards does not prove the source is empty. Call list_post_links; open a real permalink if links are available.'
                self.announce('Browser Use: chưa đọc được card; cần kiểm tra permalink thực tế của nguồn.')
            if self.last_skip:
                message += ' Last skip: ' + self.last_skip
            if self.empty_batches >= 4:
                return self.result(message + ' No progress in four reads; stopping.', is_done=True, success=False)
            return self.result(message)

        @tools.action('Scroll the dedicated source tab to reveal more posts. Then call collect_visible_posts.', terminates_sequence=True)
        async def scroll(down: bool = True, pages: int = 1):
            await self.front()
            distance = max(1, min(pages, 3)) * 1100 * (1 if down else -1)
            self.announce(f'Browser Use · AI cuộn trang {distance} px…')
            await self.page.mouse.wheel(0, distance)
            await asyncio.sleep(1)
            return self.result('Scrolled. Call collect_visible_posts to read newly visible posts.')

        @tools.action('Wait briefly for Facebook to load, then inspect or collect visible posts.')
        async def wait(seconds: int = 3):
            await self.front()
            await asyncio.sleep(max(1, min(seconds, 5)))
            return self.result('Waited. Call collect_visible_posts or scroll if more content is needed.')

        @tools.action('Finish with an honest summary after using collection tools. Do not report success before reading posts.')
        async def done(text: str, success: bool = True):
            if not self.reads and not self.captured:
                return self.result('No post collection has run. Call collect_visible_posts before finishing.')
            if not self.captured:
                success = False
            return self.result(text, is_done=True, success=success)

        @tools.action('List observed Facebook post permalinks when a particular post needs to be opened. Prefer collecting directly from the feed.')
        async def list_post_links():
            data = await discover(self.view, self.captured | self.skipped)
            if self.stall.repeated(data, len(self.captured)):
                return self.result('Same links returned three times without progress.', is_done=True, success=False)
            return self.result(json.dumps(data, ensure_ascii=False))

        @tools.action('Expand visible See more / Xem thêm text in the dedicated content tab.')
        async def expand_post_text():
            await self.page.evaluate(EXPAND_JS)
            return self.result('Visible post text expanded.')

        @tools.action('Save a post from its currently opened permalink when automatic reading could not extract it. Copy observed fields verbatim.')
        async def capture_post(post: ObservedPost):
            snapshot = await self.page.evaluate(SNAPSHOT_JS)
            try:
                observed = await self.public.validate(post, snapshot)
            except ValueError as error:
                return self.skip(snapshot.get('url', ''), str(error))
            return await self.save(observed)

        return tools
