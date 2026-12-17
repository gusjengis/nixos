"""Run in HA's Python environment; pass a patched media_browser.py to test before deployment."""
import importlib.util
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from homeassistant.components.media_player import MediaClass, SearchMediaQuery
from music_assistant_models.enums import MediaType
from music_assistant_models.media_items import SearchResults

if len(sys.argv) > 1 and sys.argv[1].endswith('.py'):
    path = sys.argv.pop(1)
    spec = importlib.util.spec_from_file_location(
        'homeassistant.components.music_assistant.media_browser', path)
    browser = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(browser)
else:
    from homeassistant.components.music_assistant import media_browser as browser


def item(name, kind=MediaType.TRACK, provider='library', available=True, artists=()):
    return SimpleNamespace(name=name, media_type=kind, available=available,
                           uri=f'{provider}://{kind.value}/{name}', artists=artists)


class LibrarySearchTests(unittest.IsolatedAsyncioTestCase):
    def client(self, *results):
        return SimpleNamespace(music=SimpleNamespace(search=AsyncMock(side_effect=results),
            get_item_by_uri=AsyncMock()), get_media_item_image_url=Mock(return_value=None))

    async def search(self, client, text, **kwargs):
        return await browser.async_search_media(client, SearchMediaQuery(search_query=text, **kwargs))

    async def test_library_song_beats_artist_and_album(self):
        c = self.client(SearchResults(artists=[item('Alive Band', MediaType.ARTIST)],
            albums=[item('Alive', MediaType.ALBUM)], tracks=[item('Alive')]))
        r = await self.search(c, 'Alive')
        self.assertEqual(r.result[0].media_class, MediaClass.TRACK)
        self.assertEqual(c.music.search.await_count, 1)
        self.assertTrue(c.music.search.call_args.kwargs['library_only'])

    async def test_staying_alive_spelling_before_global(self):
        c = self.client(SearchResults(), SearchResults(tracks=[item('Stayin Alive')]))
        r = await self.search(c, 'staying alive')
        self.assertIn('library://track/', r.result[0].media_content_id)
        self.assertEqual(c.music.search.call_args.args[0], 'stayin alive')
        self.assertTrue(all(x.kwargs['library_only'] for x in c.music.search.call_args_list))

    async def test_global_fallback(self):
        c = self.client(SearchResults(), SearchResults(tracks=[item('New Song', provider='qobuz')]))
        r = await self.search(c, 'New Song')
        self.assertIn('qobuz://', r.result[0].media_content_id)
        self.assertNotIn('library_only', c.music.search.call_args.kwargs)

    async def test_unavailable_library_item_allows_fallback(self):
        c = self.client(SearchResults(tracks=[item('Gone', available=False)]),
                        SearchResults(tracks=[item('Gone', provider='qobuz')]))
        r = await self.search(c, 'Gone')
        self.assertIn('qobuz://', r.result[0].media_content_id)

    async def test_by_artist_is_track_search(self):
        c = self.client(SearchResults(), SearchResults(tracks=[item('Give Me Something')]))
        await self.search(c, 'Give Me Something by Vulfpeck')
        self.assertEqual(c.music.search.call_args.args[0], 'Vulfpeck - Give Me Something')
        self.assertEqual(c.music.search.call_args.kwargs['media_types'], [MediaType.TRACK])

    async def test_literal_by_in_title_preserved(self):
        c = self.client(SearchResults(tracks=[item('Stand By Me')]))
        r = await self.search(c, 'Stand By Me')
        self.assertEqual(r.result[0].title, 'Stand By Me')
        self.assertEqual(c.music.search.await_count, 1)

    async def test_artist_from_saved_album(self):
        artist = item('C418', MediaType.ARTIST)
        c = self.client(SearchResults(albums=[item('Minecraft', MediaType.ALBUM, artists=[artist])]))
        c.music.get_item_by_uri.return_value = artist
        r = await self.search(c, 'C418')
        self.assertEqual(r.result[0].media_class, MediaClass.ARTIST)
        self.assertEqual(r.result[0].title, 'C418')

    async def test_exact_artist_beats_related_track(self):
        c = self.client(SearchResults(artists=[item('Vulfpeck', MediaType.ARTIST)], tracks=[item('1612')]))
        r = await self.search(c, 'Vulfpeck')
        self.assertEqual(r.result[0].media_class, MediaClass.ARTIST)

    async def test_explicit_album_filter_preserved(self):
        c = self.client(SearchResults(albums=[item('Abbey Road', MediaType.ALBUM)]))
        await self.search(c, 'Abbey Road', media_filter_classes=[MediaClass.ALBUM])
        self.assertEqual(c.music.search.call_args.kwargs['media_types'], [MediaType.ALBUM])

    async def test_url_search_unchanged(self):
        c = self.client(SearchResults(tracks=[item('URL Song', provider='qobuz')]))
        await self.search(c, 'https://example.com/track')
        self.assertNotIn('library_only', c.music.search.call_args.kwargs)

    async def test_contextual_search_unchanged(self):
        c = self.client(SearchResults(tracks=[item('Some Song')]))
        await self.search(c, 'Some Song', media_content_id='tracks')
        self.assertNotIn('library_only', c.music.search.call_args.kwargs)

    async def test_no_results_remain_empty(self):
        c = self.client(SearchResults(), SearchResults())
        self.assertEqual((await self.search(c, 'absent')).result, [])


if __name__ == '__main__':
    unittest.main()
