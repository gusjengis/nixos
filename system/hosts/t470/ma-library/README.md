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

Deployment: `../music_assistant.nix` pins server 2.11.1, frontend 2.17.405.post1
and YouTube Music Free 1.3.0. `server.patch` and `frontend.patch` carry indexed
listing playback and linked-item-first search. `provider.patch` preserves the
video and playlist metadata fallbacks. `whole-library.patch` runs after the
server patch and also exposes `music/saved_mix`. MA 2.11 returns playlist tracks
as a paged list; request all tracks for both collection types.

The December 19 deployment replaced only the Music Assistant systemd unit on
t470. The full host checkout has unrelated untracked Home Assistant inputs.
`/usr/local/lib/systemd/system-generators/ma211-boot` redirects only the
original 2.10.3 unit to the tested Nix unit after reboot. After a full NixOS
switch and boot with this module, verify the new unit and remove the generator
and temporary `ma211-*` GC roots. Keep the backup until rollback is no longer
needed.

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

To remove just collection expansion, remove the `wholeLibrary` and helper
mounts and restore the music-controller mount from `musicAssistantFork`.
To roll back the server release, stop MA, preserve the current volume separately,
and restore the matching data and unit from
`/var/backups/musicassistant/2.10.3-before-2.11.1/` on t470. Disable the
generator before reactivating the old unit. Never point 2.10.3 at migrated data.
