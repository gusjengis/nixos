# Library-first Assist music search

HA's Music Assistant adapter previously flattened global results by media type
(artists before albums before tracks). Assist plays the first result, so an
unrelated global artist could beat a saved song. Separately, MA's artist enqueue
default was `all_tracks`, which includes unsaved provider tracks.

`../home_assistant.nix` mounts a patched `media_browser.py` built from the exact
2026.12.2 upstream source. Source hash and HA image are pinned; rebase/test the
patch when upgrading HA. This is an intentional immutable Nix deployment file,
not an editable application preference. No custom integration or extra service.

Policy for root `media_player.search_media` (including Assist):

1. Search available library items before global providers, across media types.
2. Retry the common speech spelling `staying` → `stayin` locally on an empty
   result; this also tolerates apostrophes through MA's normal search handling.
3. Recover an exact artist from saved album/track artist metadata even when the
   artist wasn't explicitly saved in the Artists listing (e.g. C418).
4. Rank exact names ahead of related matches; an exact track beats a same-name
   album. Artist-name queries still select that artist rather than an arbitrary
   song tagged with the artist.
5. A simple `title by artist` becomes MA's `artist - title` track search. Exact
   saved titles containing “by”, such as “Stand By Me”, are preserved.
6. Fall back to global search only if no available library candidate exists.

Explicit media-class filters, URL lookups, and contextual album/playlist/artist
browsing keep their existing scope. This is not a general natural-language
parser, transcription correction service, or fuzzy artist-name resolver. MA's
direct `music_assistant.search` service remains its explicit global/library API;
future LLM tools should use the media-player adapter or request library first.

MA's existing persistent core preference was changed through its authenticated
API, not by editing a running database:

```
config/core/save
domain: player_queues
values:
  default_enqueue_select_artist: prefer_library
```

Artist playback uses saved music, falling back to provider top tracks only when
none exists. `../ma-library/` expands that definition to include songs in saved
albums and static playlists, without individually saving/favoriting them. This
preference applies to artist playback from MA's UI too. Back up MA `/data`
alongside HA `/config` and this Nix repo.

## Verification and rollback

Run `test_library_search.py` using HA's Python environment. An optional path to
the generated `media_browser.py` tests it before deployment. Tests cover library
priority, spelling, artist metadata, title-by-artist, fallback, unavailable items,
explicit filters, URLs, contextual search, and empty results.

Live HA search/conversation checks after deployment: `staying alive` selects
Bee Gees `library://track/1042`; `Give Me Something by Vulfpeck` selects
`library://track/1605`; Vulfpeck and C418 select their library artist. Their
queues initially contained 39/39 and 1/1 individually saved tracks respectively.
That narrow expansion prompted the subsequent whole-library correction in
`../ma-library/`: saved album/playlist contents count too.
An unsaved `Espresso` lookup falls back to provider results. Test playback was
paused afterward; Sendspin and the native satellite were not reconfigured.

Rollback: remove the additional media-browser volume mount and rebuild/restart
HA. Restore `default_enqueue_select_artist` to `all_tracks` through MA's settings
or `config/core/save` API. No library/queue data migration occurred.
