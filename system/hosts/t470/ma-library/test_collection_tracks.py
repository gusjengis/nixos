"""Run with Music Assistant's Python; helper path may be supplied before deployment."""
import asyncio
import importlib.util
import logging
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from music_assistant_models.media_items import Artist, ProviderMapping, Track

if len(sys.argv) > 1:
    spec = importlib.util.spec_from_file_location('music_assistant.helpers.collection_tracks', sys.argv.pop(1))
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
else:
    from music_assistant.helpers import collection_tracks as module


def track(name, artist='C418', version=''):
    mapping = ProviderMapping(item_id=name, provider_domain='qobuz', provider_instance='qobuz--1')
    return Track(item_id=name, provider='qobuz', name=name, version=version,
                 provider_mappings={mapping}, artists=[Artist(item_id=artist,
                 provider='qobuz', name=artist, provider_mappings={mapping})])


class MixTests(unittest.TestCase):
    def test_filters_combine_and_use_album_genre(self):
        song = track('Blue Moon')
        parent = SimpleNamespace(name='Night', year=1975, metadata=SimpleNamespace(genres={'Jazz'}))
        membership = {song.uri: [('album', parent)]}
        rows = [(song, True), (song, False), (track('Moonless', 'Other'), True)]
        filters = dict(artists='C418', genres='jazz', min_year=1970, title_contains='moon')
        result = module.select_mix(rows, {}, membership, filters)
        self.assertEqual(result['uris'], [song.uri])
        for extra in [dict(max_year=1974), dict(exclude_artists='C418'), dict(title_contains='sun')]:
            self.assertEqual(module.select_mix(rows, {}, membership, filters | extra)['total'], 0)

    def test_japanese_and_limit(self):
        songs = [track('あした'), track('さくら'), track('Other')]
        result = module.select_mix([(s, True) for s in songs], {}, {}, dict(japanese=True, limit=1))
        self.assertEqual(result['total'], 2)
        self.assertEqual(len(result['uris']), 1)
        self.assertNotIn(songs[-1].uri, result['uris'])


class Controller:
    def __init__(self, kind, items, contents):
        self.items = items
        self.contents = contents
        self.calls = 0
        if kind == 'playlist':
            self.tracks = self.playlist_tracks

    async def iter_library_items(self, provider=None):
        for item in self.items:
            yield item

    async def tracks(self, item_id, provider):
        self.calls += 1
        value = self.contents[item_id]
        if isinstance(value, Exception):
            raise value
        await asyncio.sleep(0)
        return value

    async def playlist_tracks(self, item_id, provider):
        for value in await Controller.tracks(self, item_id, provider):
            yield value


def collection(name, dynamic=False):
    return SimpleNamespace(uri='library://'+name, item_id=name, provider='library',
                           available=True, is_dynamic=dynamic)


class CollectionTests(unittest.IsolatedAsyncioTestCase):
    def mass(self):
        return SimpleNamespace(music=SimpleNamespace(
            albums=Controller('album', [collection('album')], {'album':[track('Sweden'),track('Dreiton')]}),
            playlists=Controller('playlist', [collection('playlist')], {'playlist':[track('Sweden'),track('Playlist Only')]}),
            get_active_provider_instances=lambda: ['qobuz--1']))

    async def test_album_and_playlist_contents_deduped(self):
        result = await module.collection_tracks(self.mass())
        self.assertEqual([t.name for t in result], ['Sweden','Dreiton','Playlist Only'])

    async def test_cached_contents_and_removed_collection(self):
        mass = self.mass()
        await module.collection_tracks(mass)
        await module.collection_tracks(mass)
        self.assertEqual(mass.music.albums.calls, 1)
        mass.music.albums.items = []
        result = await module.collection_tracks(mass)
        self.assertEqual([t.name for t in result], ['Sweden','Playlist Only'])

    async def test_refresh_observes_playlist_removal(self):
        mass = self.mass()
        await module.collection_tracks(mass)
        mass.music.playlists.contents['playlist'] = []
        with patch.object(module, 'TTL', 0):
            result = await module.collection_tracks(mass)
        self.assertNotIn('Playlist Only', [t.name for t in result])

    async def test_dynamic_playlist_not_treated_as_saved_songs(self):
        mass = self.mass()
        mass.music.playlists.items[0].is_dynamic = True
        result = await module.collection_tracks(mass)
        self.assertEqual(mass.music.playlists.calls, 0)
        self.assertEqual(len(result), 2)

    async def test_failure_does_not_resurrect_old_snapshot(self):
        mass = self.mass()
        await module.collection_tracks(mass)
        mass.music.albums.contents['album'] = RuntimeError('offline')
        with patch.object(module, 'TTL', 0):
            result = await module.collection_tracks(mass)
        self.assertNotIn('Dreiton', [t.name for t in result])

    async def test_provider_scope_not_reused(self):
        mass = self.mass()
        await module.collection_tracks(mass)
        mass.music.get_active_provider_instances = lambda: ['other']
        result = await module.collection_tracks(mass)
        self.assertEqual(mass.music.albums.calls, 2)
        self.assertEqual(result, [])

    async def test_concurrent_requests_share_content_fetch(self):
        mass = self.mass()
        await asyncio.gather(module.collection_tracks(mass), module.collection_tracks(mass))
        self.assertEqual(mass.music.albums.calls, 1)
        self.assertEqual(mass.music.playlists.calls, 1)

    async def test_empty_provider_scope_returns_no_collections(self):
        mass = self.mass()
        mass.music.get_active_provider_instances = lambda: []
        self.assertEqual(await module.collection_tracks(mass), [])
        self.assertEqual(mass.music.albums.calls, 0)

    def test_title_artist_and_qualified_match(self):
        tracks = [track('Sweden'),track('Sweden','Other'),track('Something','C418')]
        self.assertEqual(len(module.matching_tracks(tracks,'Sweden')),2)
        self.assertEqual(len(module.matching_tracks(tracks,'C418')),2)
        self.assertEqual(module.matching_tracks(tracks,'C418 - Sweden'),tracks[:1])

    def test_versions_preserved_unavailable_excluded(self):
        original = track('Sweden')
        remix = track('Sweden',version='Remix')
        unavailable = track('Unavailable')
        unavailable.provider_mappings = set()
        result = module.unique_tracks([original,track('Sweden'),remix,unavailable])
        self.assertEqual(result,[original,remix])


@unittest.skipUnless(os.environ.get('MA_TEST_INTEGRATION'), 'requires deployed MA patch')
class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    mass = CollectionTests.mass
    async def test_artist_uses_collections_without_saved_artist_row(self):
        from music_assistant.controllers.player_queues.media_resolver import MediaResolver
        mass = self.mass()
        resolver = MediaResolver(SimpleNamespace(mass=mass, logger=logging.getLogger(), domain='player_queues'))
        resolver._resolve_library_artist = AsyncMock(return_value=None)
        mass.music.artists = SimpleNamespace(top_tracks=AsyncMock())
        mass.config = SimpleNamespace(get_raw_core_config_value=lambda *args: 'prefer_library')
        result = await resolver.get_artist_tracks(track('x').artists[0])
        self.assertEqual({t.name for t in result}, {'Sweden','Dreiton','Playlist Only'})
        mass.music.artists.top_tracks.assert_not_awaited()

    async def test_artist_global_fallback_only_if_no_saved_content(self):
        from music_assistant.controllers.player_queues.media_resolver import MediaResolver
        mass = self.mass()
        mass.music.albums.items = []
        mass.music.playlists.items = []
        resolver = MediaResolver(SimpleNamespace(mass=mass, logger=logging.getLogger(), domain='player_queues'))
        resolver._resolve_library_artist = AsyncMock(return_value=None)
        mass.music.artists = SimpleNamespace(top_tracks=AsyncMock(return_value=[track('Global')]))
        mass.config = SimpleNamespace(get_raw_core_config_value=lambda *args: 'prefer_library')
        result = await resolver.get_artist_tracks(track('x').artists[0])
        self.assertEqual([t.name for t in result], ['Global'])
        mass.music.artists.top_tracks.assert_awaited_once()

    async def test_library_search_finds_album_and_playlist_only_songs(self):
        from music_assistant.controllers.music.controller import MusicController
        from music_assistant_models.enums import MediaType
        mass = self.mass()
        controller = SimpleNamespace(search=AsyncMock(return_value=[]))
        music = SimpleNamespace(mass=mass, get_controller=lambda kind: controller)
        for query in ['Sweden','Playlist Only']:
            result = await MusicController.search_library(music, query, [MediaType.TRACK], limit=5)
            self.assertEqual([t.name for t in result.tracks], [query])


if __name__ == '__main__':
    unittest.main()
