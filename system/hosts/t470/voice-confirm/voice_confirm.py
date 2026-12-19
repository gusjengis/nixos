"""PC Assist confirmation. Only the audio owner can release playback."""
import asyncio
import re
from contextvars import ContextVar
from uuid import uuid4

from homeassistant.core import callback
from homeassistant.helpers.intent import IntentHandleError, IntentResponseType

SATELLITE = 'assist_satellite.pc_voice_assistant'
DEVICE = 'f145ab0088e03018b7837ad860944568'
TRANSPORT = {'HassMediaNext', 'HassMediaPrevious', 'HassMediaUnpause'}
playback = ContextVar('pc_voice_playback', default=None)
music_turn = ContextVar('music_turn', default=None)


def music_request(text):
    # Keep single-result tools out of clearly plural library requests. Qwen
    # still interprets filters and can select mixes for other phrasings.
    tracks_only = bool(re.search(r'\btracks\b', text, re.I))
    plural = re.search(r'\b(songs|mix|music|tunes)\b', text, re.I)
    named = re.search(r'\b(album|playlist|song|track)\b', text, re.I)
    return {'mix_only': tracks_only or bool(plural and not named),
            'tracks_only': tracks_only, 'queried': False}


def pc(source):
    return source.satellite_id == SATELLITE or (
        not source.satellite_id and source.device_id == DEVICE)


async def chime(hass):
    ticket = uuid4().hex
    drained = asyncio.Event()

    @callback
    def finished(event):
        if event.data.get('ticket') == ticket:
            drained.set()

    remove = hass.bus.async_listen('pc_voice_drained', finished)
    try:
        hass.bus.async_fire('pc_voice_confirm', {'ticket': ticket})
        await asyncio.wait_for(drained.wait(), 4)
        return True
    except TimeoutError:
        return False
    finally:
        remove()


async def before_music(source):
    if pc(source) and not await chime(source.hass):
        raise IntentHandleError('The speaker was not ready to play music')


async def call_tool(hass, api, tool_input):
    """Keep the PC audio handoff around native Music Assistant MCP calls."""
    from homeassistant.exceptions import HomeAssistantError

    name = tool_input.tool_name
    args = tool_input.tool_args
    music = name.startswith('music-assistant__')
    tool = name.removeprefix('music-assistant__') if music else ''
    turn = music_turn.get()
    if turn and turn['mix_only'] and tool in ('play', 'search_music'):
        raise HomeAssistantError('Use media_player__saved_mix for this library mix; do not search the catalog.')
    starts_audio = (tool == 'play' and args.get('mode', 'replace') == 'replace') or (
        tool == 'control_player' and args.get('command') in ('play', 'play_pause', 'next', 'previous'))
    played = playback.get()
    if starts_audio and played is not None and not await chime(hass):
        raise HomeAssistantError('The speaker was not ready to play music')
    result = await api.async_call_tool(tool_input)
    if starts_audio and played is not None and not result.error:
        played.append(args.get('player'))
    return result


async def confirm(hass, result, played=False):
    response = result.response
    source = response.intent
    # An ordinary LLM answer also defaults to ACTION_DONE, but has no intent.
    if (result.continue_conversation or response.failed_results
            or response.response_type != IntentResponseType.ACTION_DONE
            or response.reprompt or '?' in response.speech.get('plain', {}).get('speech', '')):
        return False
    if played:
        return True
    if not source or source.intent_type.startswith(('HassGet', 'HassList', 'HassQuery')):
        return False
    if source.intent_type in TRANSPORT or source.intent_type == 'HassMediaSearchAndPlay':
        return pc(source)  # Already confirmed before dispatch.
    return await chime(hass)
