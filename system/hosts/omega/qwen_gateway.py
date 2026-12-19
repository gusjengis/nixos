"""Serve llama.cpp to Assist, OpenCode and existing Ollama chat clients."""
import json
from aiohttp import ClientSession, ClientTimeout, ClientError, web

MODEL = 'qwen4:35b-a3b'
LLAMA = 'http://127.0.0.1:18080/v1'
OLLAMA = 'http://127.0.0.1:11435'
VOICE = '''Speak briefly. To listen for an answer, end your reply with one direct question and a final ? character. Put examples before the question. Never add a follow-up after a completed request. If the user says stop or never mind, acknowledge briefly and finish.
For music, use the official music-assistant__ MCP tools for individual songs, named albums/playlists, playback controls, queues, volume, grouping and favorites. Use the requested player or default to the current room without asking where; in the Office the Music Assistant player is named pc. Before targeting a player, call music-assistant__get_players unless its online player_id is already known from a tool result in this conversation. Names can be duplicated by stale offline players: always pass the available player's player_id, not its name. Never invent speakers. Use media_player__saved_mix for artist collections, plural songs/tracks, genres and filtered saved-library mixes, preserving all filters without catalog fallback. Search is not playback: call music-assistant__play with the returned uri and player_id. Only say music is playing after a playback tool succeeds in this turn; if the user retries, execute playback again. If MCP is unavailable, report the failure rather than silently using legacy music tools.'''


async def voice_stream(source, response):
    # HA checks only the final character. Preserve streaming, including tool deltas.
    speech = ''
    async for line in source:
        if line.startswith(b'data:') and line[5:].strip() != b'[DONE]':
            event = json.loads(line[5:])
            for choice in event.get('choices', []):
                delta = choice['delta']
                speech += delta.get('content') or ''
                if choice.get('finish_reason') == 'stop' and needs_question_mark(speech):
                    delta['content'] = (delta.get('content') or '') + '?'
                    line = b'data: ' + json.dumps(event).encode() + b'\n'
        await response.write(line)


def needs_question_mark(speech):
    question, mark, tail = speech.rpartition('?')
    return bool(mark and question.strip() and tail.strip().lower().startswith(
        ('for example', 'for instance', 'e.g.', 'such as', 'your options are', 'you can choose')))


def chat(data):
    messages = data['messages']
    for msg in messages:
        if images := msg.pop('images', []):
            msg['content'] = [dict(type='text', text=msg.get('content', ''))] + [
                dict(type='image_url', image_url={'url': 'data:image/' +
                     ('png' if image.startswith('iVBOR') else 'jpeg') + ';base64,' + image})
                for image in images]
    body = dict(model=MODEL, messages=messages, stream=False)
    for key, value in data.get('options', {}).items():
        if key in ('temperature', 'top_p', 'top_k', 'seed', 'stop', 'num_predict'):
            body['max_tokens' if key == 'num_predict' else key] = value
    if fmt := data.get('format'):
        body['response_format'] = ({'type': 'json_object'} if fmt == 'json' else
            {'type': 'json_schema', 'json_schema': {'name': 'result', 'schema': fmt}})
    if 'tools' in data:
        body['tools'] = data['tools']
    body['chat_template_kwargs'] = {'enable_thinking': bool(data.get('think', False))}
    return body


async def route(req):
    path = req.path
    data = await req.json() if req.method == 'POST' else {}
    qwen = data.get('model') in (MODEL, 'qwen3.8:27b')
    voice = path.startswith('/voice/v1/')
    legacy = path == '/api/chat' and qwen
    if legacy:
        url = LLAMA + '/chat/completions'
        data = chat(data)
    elif path in ('/voice/v1/models', '/v1/models'):
        url = LLAMA + '/models'
    elif path == '/voice/v1/chat/completions' or (path == '/v1/chat/completions' and qwen):
        url = LLAMA + '/chat/completions'
        data['model'] = MODEL
        if voice:
            messages = data['messages']
            if messages[0]['role'] == 'system':
                messages[0]['content'] += '\n' + VOICE
            else:
                messages.insert(0, dict(role='system', content=VOICE))
        effort = data.pop('reasoning_effort', None)
        if voice or effort:
            off = voice or effort in ('none', 'off')
            data['chat_template_kwargs'] = {'enable_thinking': not off,
                                             'reasoning_effort': 'off' if off else effort}
    elif path in ('/api/embed', '/api/embeddings', '/api/tags', '/api/version',
                  '/api/ps', '/api/show', '/api/chat', '/v1/chat/completions'):
        url = OLLAMA + path
    else:
        raise web.HTTPNotFound()
    try:
        async with ClientSession(timeout=ClientTimeout(total=900)) as client:
            async with client.request(req.method, url, json=data if data else None) as r:
                if legacy and r.status == 200:
                    result = await r.json()
                    choice = result['choices'][0]
                    return web.json_response(dict(model=MODEL, message=choice['message'],
                        done=True, done_reason=choice['finish_reason']))
                if voice and r.status == 200 and req.method == 'POST' and not data.get('stream'):
                    result = await r.json()
                    message = result['choices'][0]['message']
                    if needs_question_mark(message.get('content') or ''):
                        message['content'] += '?'
                    return web.json_response(result)
                response = web.StreamResponse(status=r.status, headers={
                    'Content-Type': r.headers.get('Content-Type', 'application/json')})
                await response.prepare(req)
                if voice and r.content_type == 'text/event-stream':
                    await voice_stream(r.content, response)
                    return response
                async for chunk in r.content.iter_any():
                    await response.write(chunk)
                return response
    except (ClientError, TimeoutError) as exc:
        raise web.HTTPBadGateway(text=str(exc)) from exc


if __name__ == '__main__':
    app = web.Application(client_max_size=64 * 1024**2)
    app.router.add_route('*', '/{path:.*}', route)
    web.run_app(app, host='0.0.0.0', port=11434)
