# Whole-library music selection

User definition: saved tracks, saved albums and their songs, saved static
playlists and their songs, and saved artist entities all belong to the library.
Saving an artist does **not** make their entire provider discography saved music.

MA's native `prefer_library` artist selection previously expanded only individual
saved tracks. `whole-library.patch` adds read-only collection membership to both
the MA library-search tool and artist queue expansion. It reuses existing
provider album/playlist retrieval; it does not import/favorite their songs into
the Tracks list or change streaming-service favorites.

`collection_tracks.py` enumerates the actual saved albums/playlists on each
request. It expands available static collections with concurrency capped at six,
shares in-flight fetches, and caches contents in memory for five minutes per
user/provider scope. Removed collections are excluded at the next membership
resolution. Playlist changes can take up to five minutes to appear, plus native
MA search/provider cache freshness. First lookup after restart can take longer;
subsequent requests reuse the snapshots. Provider failures are logged and aren't
treated as known saved membership. Unavailable tracks are excluded.

Duplicate songs across Tracks/albums/playlists are collapsed by title, version,
and artist names; versions/remixes remain distinct. Direct saved tracks take
precedence. Matching supports title/artist and MA's existing `artist - title`
query form. HA's separately pinned adapter still supplies cross-type library
priority and simple `title by artist` parsing.

Dynamic discovery/radio playlists do not define a finite set of saved songs;
their generated provider recommendations aren't silently made library matches.
The playlists themselves remain searchable and playable normally. Other saved
media types (radio, podcasts, audiobooks) retain their native library searches.

Deployment: `../music_assistant.nix` applies the small patch to the pinned server
fork, mounts the two generated controller files and this helper read-only. Rebase
when upgrading the server fork. Existing Sendspin clients/UI are unchanged.

Tests: run `test_collection_tracks.py` with MA's Python. Set
`MA_TEST_INTEGRATION=1` to also test the deployed search/artist resolver paths.
Tests cover album/playlist-only songs, deduplication, versions, cache scope and
refresh, removal, concurrent requests, failed collections, and provider fallback.

Live verification: C418 artist playback expanded to 54 songs spanning the saved
Minecraft Volume Alpha and Volume Beta albums. “Sweden by C418” selected the
album song even though the individually saved C418 Tracks listing still contains
only Dreiton. A Brain.fm song found only inside saved Focus playlist 64 also
matched library-only search. Initial collection warmup took 187 seconds; warm
HA conversation requests took about 4–5 seconds. Provider content caches are
persistent (Qobuz albums 30 days, playlists 3 hours), while the scoped merged
snapshots are in memory. Test playback was paused afterward.

Rollback: remove the `wholeLibrary` controller/helper mounts and restore the
original music-controller mount from `musicAssistantFork`, then rebuild/restart
MA. No library data migration or favorite changes need reversing.
