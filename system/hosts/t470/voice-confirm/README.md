# Voice playback and Music Assistant MCP

The Qwen voice conversation selects both HA's `assist` API and the native HA
`mcp` integration pointed at Music Assistant's authenticated `/mcp` endpoint.
MA 2.11.1 supplies the server and all 15 music tools; no custom MCP bridge,
extra listener, or public port is needed. The existing HA/MA token remains in
HA's private config-entry storage, never in this repository or the Nix store.

- `qwen_gateway.py` on Omega prefers official `music-assistant__*` tools.
- Always resolve the **available player ID** with `get_players`. Stale offline
  players may share the name `pc`; passing the name can select the wrong player.
- Legacy HA media search/play tools are omitted while the MA MCP entry is
  loaded. Other HA controls remain available.
- `media_player__saved_mix` remains for filtered saved-library collections.
  Official MCP currently lacks equivalent queries. Plural library requests
  cannot silently fall back to single-result catalog search.
- `confirm.patch` routes conversation tool dispatch through `voice_confirm.call_tool`.
  Non-MA tools pass through unchanged. Official play/resume/skip calls keep the
  PC audio-owner handoff/chime, and only successful playback calls suppress
  the redundant spoken acknowledgement. Read operations and enqueue-only
  calls do not claim playback.

## One-time migration

HA's current manual MCP flow supports OAuth but does not expose its already
supported static `api_token` field. `setup_mcp.py` adds a native config entry,
reuses HA's existing MA credentials, and selects that API on the single llama.cpp
conversation. It does not replace the conversation model or other integrations.

**Stop HA first.** Run the script in the HA image against its `/config` volume;
without `--apply` it only validates and prints non-secret entry/API identifiers.
With `--apply` it creates a mode-0600
`/config/.storage/core.config_entries.before-music-mcp` backup and atomically
updates storage. Existing backup files are never overwritten. Restart HA after
applying. A repeated migration is idempotent.

Run `test_mcp.py` in the HA Python environment for focused handoff and migration
tests. Nix builds verify that all upstream-source patches apply with zero fuzz.

## Rollback

Stop HA, preserve the current config entry file separately, and restore
`core.config_entries.before-music-mcp` to `core.config_entries`. Reactivate the
pre-migration T470 and Omega NixOS generations, then restart HA. The official
MA server/provider itself is unchanged. Restore the whole backup only immediately
after migration; after subsequent integration edits, remove the MCP entry and
its `llm_hass_api` selection instead of discarding those later edits.
