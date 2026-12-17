"""Hold-to-talk companion for the native Linux Voice Assistant satellite."""
import fcntl
import os
from pathlib import Path
import shlex
import signal
import socket
import subprocess
import sys
import tempfile
import time


def token():
    for line in (Path.home() / '.config/secrets/api_keys/env_vars').read_text().splitlines():
        key, _, value = line.removeprefix('export ').partition('=')
        if key == 'HA_LONG_LIVED_TOKEN':
            return shlex.split(value)[0]
    raise RuntimeError('Missing HA_LONG_LIVED_TOKEN')


def record(control, path):
    recorder = subprocess.Popen(['pw-record', '--target', os.environ['ASSIST_MIC'],
                                 '--rate', '16000', '--channels', '1', '--format', 's16', path])
    try:
        control.settimeout(30)
        control.recv(1)
    finally:
        recorder.send_signal(signal.SIGINT)
        try:
            recorder.wait(timeout=2)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait()
    if not path.exists() or path.stat().st_size < 6400:
        raise RuntimeError('No webcam audio. Check Insta360 or hold the key longer.')


def respond(audio):
    import requests

    start = time.monotonic()
    result = requests.post(os.environ['ASSIST_ASR'], files={'file': ('speech.wav', audio)}, timeout=35)
    result.raise_for_status()
    text = result.json()['text'].strip()
    if not text:
        raise RuntimeError('No speech recognized')

    base = os.environ['ASSIST_HA']
    headers = {'Authorization': 'Bearer ' + token()}

    def post(endpoint, **data):
        result = requests.post(base + '/api/' + endpoint, headers=headers, json=data, timeout=60)
        result.raise_for_status()
        return result.json()

    context = {}
    if os.environ['ASSIST_DEVICE_ID']:
        context['device_id'] = os.environ['ASSIST_DEVICE_ID']
    satellite = os.environ.get('ASSIST_SATELLITE')
    if satellite:
        context['satellite_id'] = satellite
    result = post('conversation/process', agent_id='conversation.home_assistant',
                  language='en', text=text, **context)
    # Only retry unmatched speech, never a partially executed device command.
    if result['response'].get('data', {}).get('code') == 'no_intent_match':
        agent = 'conversation.qwen4_35b_a3b'
        result = post('conversation/process', agent_id=agent, language='en', text=text, **context)
        while satellite and result.get('continue_conversation') and result.get('conversation_id'):
            question = result['response']['speech']['plain']['speech']
            answer = post('services/assist_satellite/ask_question?return_response',
                          entity_id=satellite, question=question, preannounce=False)
            text = (answer.get('service_response') or {}).get('sentence', '')
            if not text or text.strip(' .!?').casefold() in ('stop', 'cancel', 'never mind', 'nevermind'):
                return
            result = post('conversation/process', agent_id=agent, language='en', text=text,
                          conversation_id=result['conversation_id'], **context)
    reply = result['response']['speech']['plain']['speech']
    if not reply:
        return
    if satellite:
        # Use the same output path as native timers, announcements and wake-word replies.
        post('services/assist_satellite/announce', entity_id=satellite,
             message=reply, preannounce=False)
    else:
        path = post('tts_get_url', engine_id=os.environ['ASSIST_TTS'], message=reply)['path']
        sound = requests.get(base + path, headers=headers, timeout=15)
        sound.raise_for_status()
        subprocess.run(['mpv', '--no-config', '--no-video', '--really-quiet', '-'],
                       input=sound.content, check=True, timeout=90)
    print(f'Reply completed: {time.monotonic() - start:.2f}s')


def main(action):
    runtime = Path(os.environ['XDG_RUNTIME_DIR'])
    address = str(runtime / 'ha-assist.sock')
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as control:
        if action == 'stop':
            control.sendto(b'1', address)
            return
        if action != 'start':
            raise ValueError('Usage: ha-assist start|stop')
        with (runtime / 'ha-assist.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            Path(address).unlink(missing_ok=True)
            control.bind(address)
            try:
                with tempfile.TemporaryDirectory(dir=runtime) as folder:
                    path = Path(folder) / 'command.wav'
                    record(control, path)
                    audio = path.read_bytes()
            finally:
                Path(address).unlink(missing_ok=True)
            respond(audio)


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except Exception as error:
        subprocess.run(['notify-send', 'Home Assistant', str(error)])
        raise
