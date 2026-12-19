

MIX_PROMPT = '''For music by an artist, songs/tracks (plural), genres, Japanese music, random music or any library filters, use media_player__saved_mix directly, once, without asking. Use artists even for one artist. Japanese songs means japanese=true, no genre. Resolve pronouns from conversation. Never relax filters or use catalog search on failure. Exact single songs, whole named albums and named playlists use the official music-assistant__ MCP tools when available.'''


class SavedMixTool(Tool):
    name = 'media_player__saved_mix'
    title = 'Play matching saved songs'
    description = ('Play a shuffled queue of matching library songs, including songs in saved '
                   'albums and playlists. Combine filters. Omit unspecified arguments. '
                   'For queries without playback set preview=true.')
    integration = DOMAIN
    parameters = probatio.Schema({
        **TARGET_SCHEMA,
        probatio.Optional('artists', description='One or more artist names, comma separated'): str,
        probatio.Optional('exclude_artists', description='Comma separated names'): str,
        probatio.Optional('genres', description='Comma separated genre alternatives'): str,
        probatio.Optional('title_contains'): str,
        probatio.Optional('album'): str,
        probatio.Optional('playlist'): str,
        probatio.Optional('japanese', description='Japanese music: genre or kana evidence'): bool,
        probatio.Optional('min_year'): int,
        probatio.Optional('max_year'): int,
        probatio.Optional('min_seconds'): int,
        probatio.Optional('max_seconds'): int,
        probatio.Optional('source', description='Use saved_tracks for "tracks" (Tracks tab), library for "songs" or "music" (default), saved_albums for saved albums'): str,
        probatio.Optional('order', description='shuffle (default), oldest, newest or title'): str,
        probatio.Optional('limit', description='Only when requested, 1 to 500'): int,
        probatio.Optional('preview', description='Count and sample without playback'): bool,
    })

    async def async_call(self, hass, tool_input, llm_context):
        from homeassistant import voice_confirm
        from homeassistant.exceptions import HomeAssistantError
        from homeassistant.helpers import entity_registry
        from homeassistant.components.music_assistant.helpers import get_music_assistant_client, user_from_context
        from music_assistant_models.enums import QueueOption
        from music_assistant_models.errors import MusicAssistantError

        args = _validate_args(self.parameters, tool_input.tool_args)
        entity_id = _async_match_player(hass, llm_context, args).entity_id
        entry = entity_registry.async_get(hass).async_get(entity_id)
        if not entry or entry.platform != 'music_assistant' or not entry.config_entry_id:
            raise HomeAssistantError('Select a Music Assistant player')
        mass = get_music_assistant_client(hass, entry.config_entry_id)
        user = user_from_context(llm_context.context)
        preview = args.pop('preview', False)
        filters = {k: v for k, v in args.items() if not k.startswith('player_')}
        turn = voice_confirm.music_turn.get()
        if turn is not None:
            if turn['queried']:
                raise HomeAssistantError('Do not retry with different filters. Report the first result.')
            turn['queried'] = True
            if turn['tracks_only']:
                filters['source'] = 'saved_tracks'
        try:
            result = await mass.send_command('music/saved_mix', filters=filters, user=user)
            uris = result.pop('uris')
            if not uris:
                return ToolResult(data={'matched': 0, 'message': 'No saved matches. Stop; do not search elsewhere.'})
            if preview:
                return ToolResult(data=result)
            played = voice_confirm.playback.get()
            if played is not None and not await voice_confirm.chime(hass):
                raise HomeAssistantError('Speaker not ready')
            await mass.player_queues.play_media(entry.unique_id, media=uris, option=QueueOption.REPLACE,
                                                shuffle=False, radio_mode=False, user=user)
            if played is not None:
                played.append(entity_id)
            return ToolResult(data={'success': True, 'queued': len(uris), 'matched': result['total']})
        except MusicAssistantError as exc:
            raise HomeAssistantError(f'Saved mix failed: {exc}') from exc
