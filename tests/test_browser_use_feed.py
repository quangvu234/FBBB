"""Đọc card nguồn không mở permalink; không lẫn bài khác nguồn/nhóm riêng tư."""
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from fb_scraper.browser_use.extraction import observed_card, same_source
from fb_scraper.browser_use.capture import PublicContext, PublicUnavailable
from fb_scraper.browser_use.tools import CollectionTools
from fb_scraper.common.models import CollectionOptions
from tests.test_browser_use import URL, TEXT

SOURCE = {'url': 'https://www.facebook.com/search/posts?q=vi%E1%BB%87c+l%C3%A0m', 'name': 'kw:việc làm'}


def card(url=URL, text=TEXT):
    return {'text': text, 'stats_text': 'Tác giả thử\n' + text, 'author': 'Tác giả thử', 'imgs': [],
            'labels': ['Công khai'], 'public_post': True, 'links': [{'href': url, 'text': '1h'}]}


class FeedTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_privacy_fast_path_does_not_load_about_when_header_is_clear(self):
        from fb_scraper.entities import reader
        url = 'https://www.facebook.com/groups/123'
        snapshot = {'text': 'Nhóm thử\nCông khai\n100 thành viên', 'headings': ['Nhóm thử'],
                    'name': 'Nhóm thử', 'about_page': False}
        page = SimpleNamespace(url=url)
        with patch.object(reader, 'read_snapshot', new=AsyncMock(return_value=snapshot)) as read:
            result = await reader.scrape_entity(page, url, 'group', minimal=True)
        self.assertEqual(result['privacy'], 'public')
        read.assert_awaited_once_with(page, url)

    def test_source_binding_and_real_permalink_in_each_card(self):
        self.assertTrue(same_source(SOURCE['url'].replace('+', '%20'), SOURCE['url']))
        self.assertFalse(same_source('https://www.facebook.com/search/posts?q=other', SOURCE['url']))
        with self.assertRaises(ValueError):
            observed_card(card(), SOURCE, URL)
        self.assertIsNone(observed_card(card('https://www.facebook.com/profile'), SOURCE, SOURCE['url']))
        original, fields, snapshot = observed_card(card(), SOURCE, SOURCE['url'])
        self.assertEqual(original['url'], URL)
        self.assertEqual(snapshot['page_url'], SOURCE['url'])
        self.assertIn(URL, snapshot['links'])
        self.assertEqual(fields['text'], TEXT)

    async def test_card_public_badge_never_overrides_private_group(self):
        url = 'https://www.facebook.com/groups/123/posts/456789'
        _, fields, snapshot = observed_card(card(url), SOURCE, SOURCE['url'])
        helper = SimpleNamespace(close=AsyncMock())
        public = PublicContext(SimpleNamespace(new_page=AsyncMock(return_value=helper)), SOURCE, False, lambda **_: None)
        with patch('fb_scraper.browser_use.capture.scrape_entity', new=AsyncMock(return_value={'privacy': 'private'})):
            with self.assertRaises(PublicUnavailable):
                await public.validate(fields, snapshot, observed_public=True, require_group_check=True)
        helper.close.assert_awaited_once()

    async def test_image_only_card_keeps_only_actual_facebook_attachment(self):
        raw = card(text='')
        image = 'https://scontent.example.fbcdn.net/banner.jpg'
        raw['imgs'] = [{'src': image, 'w': 500, 'h': 500}]
        _, fields, snapshot = observed_card(raw, SOURCE, SOURCE['url'])
        public = PublicContext(None, SOURCE, False, lambda **_: None)
        verified = await public.validate(fields, snapshot, observed_public=True, require_group_check=True)
        self.assertEqual(verified['text'], '')
        self.assertEqual(verified['images'], [image])

    async def test_read_scroll_read_saves_distinct_posts_without_navigating(self):
        page = SimpleNamespace(url=SOURCE['url'], bring_to_front=AsyncMock(), goto=AsyncMock(),
                               mouse=SimpleNamespace(wheel=AsyncMock()))
        public = PublicContext(None, SOURCE, False, lambda **_: None)
        saved, actions = [], {}
        async def accept(post):
            saved.append(post)
        def result(**kwargs):
            return SimpleNamespace(**{'is_done': False, **kwargs})
        class Tools:
            def action(self, *_args, **_kwargs):
                def register(function):
                    actions[function.__name__] = function
                    return function
                return register
        session = CollectionTools(page, SOURCE, CollectionOptions(max_posts=2), public, accept, lambda **_: None, result)
        session.register(Tools())
        self.assertFalse((await actions['done']('Finished', True)).is_done)
        second = card(URL.replace('123456789', '123456790'))
        with patch('fb_scraper.browser_use.tools.visible_cards', new=AsyncMock(side_effect=[[card()], [card(), second]])), \
             patch('fb_scraper.browser_use.tools.asyncio.sleep', new=AsyncMock()):
            self.assertFalse((await actions['collect_visible_posts']()).is_done)
            await actions['scroll']()
            self.assertTrue((await actions['collect_visible_posts']()).is_done)
        self.assertEqual(len(saved), 2)
        page.mouse.wheel.assert_awaited_once_with(0, 1100)
        page.goto.assert_not_awaited()
