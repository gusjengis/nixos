"""Read-only membership of saved albums/playlists; never favorite/import their songs."""
from __future__ import annotations

import asyncio
import logging
import random
import re
import time
import unicodedata

from music_assistant_models.media_items import Track

LOGGER = logging.getLogger(__name__)
TTL = 300


def normalized(value):
    value = unicodedata.normalize('NFKD', value.casefold())
    return ''.join(c for c in value if c.isalnum() or c.isspace()).strip()


def unique_tracks(tracks):
    """Keep direct library versions first; don't repeat album/playlist duplicates."""
    seen = set()
    result = []
    for track in tracks:
        if not isinstance(track, Track) or not track.available:
            continue
        key = (normalized(track.name), normalized(track.version),
               tuple(sorted(normalized(a.name) for a in track.artists)))
        if key not in seen:
            seen.add(key)
            result.append(track)
    return result


def matching_tracks(tracks, query):
    """Match title or artist; retain MA's artist - title query convention."""
    artist, separator, title = query.partition(' - ')
    title_query = normalized(title if separator else query).split()
    artist_query = normalized(artist).split() if separator else []
    matches = []
    for track in tracks:
        name = normalized(track.name)
        artists = ' '.join(normalized(a.name) for a in track.artists)
        title_matches = all(word in name for word in title_query)
        artist_matches = all(word in artists for word in artist_query)
        if (title_matches and artist_matches) or (
            not separator and all(word in artists for word in title_query)
        ):
            matches.append(track)
    return sorted(matches, key=lambda t: normalized(t.name) != ' '.join(title_query))


async def collection_tracks(mass, *, membership=None):
    """Expand saved static collections, reusing scoped provider-backed snapshots.

    Re-enumerate saved collections each request so removing an album/playlist
    excludes it immediately. Contents refresh at most every five minutes; cache
    is per user/provider scope and per collection, with shared in-flight loads.
    Dynamic discovery/radio playlists aren't finite saved song membership.
    """
    from music_assistant.controllers.webserver.helpers.auth_middleware import get_current_user

    user = get_current_user()
    scope = (getattr(user, 'user_id', None), tuple(sorted(mass.music.get_active_provider_instances())))
    if not scope[1]:
        return []
    if not hasattr(mass.music, '_saved_collection_snapshots'):
        mass.music._saved_collection_snapshots = {}
    snapshots = mass.music._saved_collection_snapshots
    collections = []
    for kind, controller in [('album', mass.music.albums), ('playlist', mass.music.playlists)]:
        async for item in controller.iter_library_items(provider=list(scope[1])):
            if item.available and not getattr(item, 'is_dynamic', False):
                collections.append((kind, item))
    active = {(scope, item.uri) for _, item in collections}
    for key in list(snapshots):
        if key[0] == scope and key not in active:
            del snapshots[key]

    semaphore = asyncio.Semaphore(6)

    async def load(kind, item):
        key = (scope, item.uri)
        entry = snapshots.setdefault(key, {'lock': asyncio.Lock(), 'at': 0, 'tracks': []})
        async with entry['lock']:
            if time.monotonic() - entry['at'] < TTL:
                return entry['tracks']
            try:
                async with semaphore:
                    if kind == 'album':
                        tracks = await mass.music.albums.tracks(item.item_id, item.provider)
                    else:
                        tracks = [track async for track in mass.music.playlists.tracks(item.item_id, item.provider)]
                tracks = [track for track in unique_tracks(tracks)
                          if any(mapping.available and mapping.provider_instance in scope[1]
                                 for mapping in track.provider_mappings)]
                entry.update(tracks=tracks, at=time.monotonic())
                return entry['tracks']
            except Exception:
                # Don't cache failures or resurrect old membership after refresh.
                LOGGER.warning('Cannot read saved collection %s', item.uri, exc_info=True)
                return []

    batches = await asyncio.gather(*(load(kind, item) for kind, item in collections))
    if membership is not None:
        for (kind, item), batch in zip(collections, batches):
            for track in batch:
                membership.setdefault(track.uri, []).append((kind, item))
        return [track for batch in batches for track in batch]
    return unique_tracks(track for batch in batches for track in batch)


def key(value):
    return normalized(value).replace(' ', '')


def select_mix(tracks, albums, membership, filters):
    """Filter before deduplication: a playlist copy may have a different URI."""
    def choices(field):
        return {key(s) for s in filters.get(field, '').split(',') if key(s)}

    artists = choices('artists')
    excluded = choices('exclude_artists')
    genres = choices('genres')
    title = normalized(filters.get('title_contains', ''))
    playlist = key(filters.get('playlist', ''))
    album_name = key(filters.get('album', ''))
    source = filters.get('source', 'library')
    order = filters.get('order', 'shuffle')
    limit = filters.get('limit', 500)
    if source not in ('library', 'saved_albums', 'saved_tracks') or not 1 <= limit <= 500:
        raise ValueError('Invalid source or limit')
    if order not in ('shuffle', 'oldest', 'newest', 'title'):
        raise ValueError('Invalid order')
    for field in ('artists', 'exclude_artists', 'genres', 'title_contains', 'playlist', 'album'):
        if field in filters and not key(filters[field]):
            raise ValueError('Empty filter')

    matches = []
    years = {}
    for track, direct in tracks:
        if source == 'saved_tracks' and not direct:
            continue
        names = {key(a.name) for a in track.artists}
        if (artists and not names & artists) or names & excluded:
            continue
        if title and title not in normalized(track.name):
            continue
        containers = membership.get(track.uri, ())
        if playlist and not any(k == 'playlist' and key(c.name) == playlist for k, c in containers):
            continue
        parent = next((c for k, c in containers if k == 'album'), None)
        if source == 'saved_albums' and not parent:
            continue
        album = parent or albums.get(getattr(track.album, 'uri', None), track.album)
        if album_name and key(getattr(album, 'name', '')) != album_name:
            continue
        year = getattr(album, 'year', None)
        if any(field in filters and (not value or (value < filters[field] if field.startswith('min')
                                                   else value > filters[field]))
               for field, value in [('min_year', year), ('max_year', year),
                                    ('min_seconds', track.duration), ('max_seconds', track.duration)]):
            continue
        tags = track.metadata.genres or getattr(getattr(album, 'metadata', None), 'genres', None) or ()
        tags = {key(tag) for tag in tags}
        if genres and not any(g in tag for tag in tags for g in genres):
            continue
        if filters.get('japanese'):
            evidence = ' '.join([track.name, getattr(album, 'name', ''), *names,
                                 track.metadata.lyrics or '', track.metadata.lrc_lyrics or ''])
            if not (tags & {'jpop', 'jrock', 'japanese'} or re.search('[ぁ-ヿ]', evidence)):
                continue
        matches.append(track)
        years[track.uri] = year
    items = unique_tracks(matches)
    if order == 'shuffle':
        random.shuffle(items)
    elif order == 'title':
        items.sort(key=lambda t: normalized(t.name))
    else:
        sign = 1 if order == 'oldest' else -1
        items.sort(key=lambda t: sign * years[t.uri] if years[t.uri] else float('inf'))
    return {'total': len(items), 'uris': [t.uri for t in items[:limit]],
            'examples': [t.name for t in items[:min(limit, 4)]]}


async def saved_mix(mass, filters):
    providers = list(mass.music.get_active_provider_instances())
    if not providers:
        return {'total': 0, 'uris': [], 'examples': []}
    membership = {}
    contained = await collection_tracks(mass, membership=membership)
    tracks = [(t, True) async for t in mass.music.tracks.iter_library_items(provider=providers)]
    tracks.extend((t, False) for t in contained)
    albums = {}
    if {'genres', 'japanese', 'min_year', 'max_year'} & filters.keys() or filters.get('order') in ('oldest', 'newest'):
        # Include unsaved parent albums for metadata only, never as song sources.
        async for album in mass.music.albums.iter_library_items(provider=providers, library_items_only=False):
            albums[album.uri] = album
            for mapping in album.provider_mappings:
                albums[f'{mapping.provider_instance}://album/{mapping.item_id}'] = album
    return await asyncio.to_thread(select_mix, tracks, albums, membership, filters)
