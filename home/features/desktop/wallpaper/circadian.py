"""Mirror HA's retained virtual day, keeping the last schedule offline."""
from datetime import datetime
import json
import math
import os
from pathlib import Path
import subprocess as sp
import threading
import time

state = Path(os.environ.get('XDG_STATE_HOME', Path.home()/'.local/state'))/'wallpaper'
cache = state/'circadian-day.json'
phase_file = state/'circadian-phase'
changed = threading.Event()


def parse(text):
    try:
        data = json.loads(text)
        rise, sunset = (datetime.strptime(data[k], '%H:%M:%S') for k in ('rise', 'sunset'))
        span = (sunset-rise).seconds
        for key in ('transition','golden','dawn','dusk','day_gain','night_gain','day_kelvin','night_kelvin'):
            if type(data[key]) is not int or data[key] < 0:
                raise ValueError(key)
        if not 0 < data['transition']*120 < span or not all(
                0 < data[p+'_gain'] <= 100 and 1000 <= data[p+'_kelvin'] <= 6500
                for p in ('day','night')):
            raise ValueError('invalid display settings')
        override = data.get('override', {})
        if not isinstance(override, dict) or any(
                type(override.get(k, 0)) not in (int, float)
                or not math.isfinite(override.get(k, 0)) for k in ('offset', 'expires')):
            raise ValueError('invalid time override')
        if abs(override.get('offset', 0)) > 86400:
            raise ValueError('invalid time offset')
    except (KeyError, TypeError) as exc:
        raise ValueError('invalid schedule') from exc
    return rise.hour*3600 + rise.minute*60 + rise.second, span, data


def lighting_seconds(now, data):
    """Only appearance uses virtual time; an offline cache cannot extend expiry."""
    override = data.get('override', {})
    offset = override.get('offset', 0) if override.get('expires', 0) > now.timestamp() else 0
    return (now.hour*3600 + now.minute*60 + now.second + offset) % 86400


def target(now, rise, span, data):
    age = (now-rise) % 86400
    left = span-age
    golden = data['golden']*60
    if age < golden or 0 < left <= golden:
        phase = 'golden'
    elif left > 0:
        phase = 'day'
    elif left > -data['dusk']*60 or age >= 86400-data['dawn']*60:
        phase = 'twilight'
    else:
        phase = 'night'
    # Screens use day settings from wake; only evening fades toward night settings.
    daylight = max(0, min(1, left/(data['transition']*60)))
    def blend(key):
        return round((1-daylight)*data['night_'+key] + daylight*data['day_'+key])
    return phase, blend('kelvin'), blend('gain')


def save(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(value+'\n')
    tmp.replace(path)


def subscribe():
    # Use the broker's own package so no network listener or HA token is needed.
    remote = '''broker=$(systemctl show -p ExecStart --value mosquitto | cut -d' ' -f2)
exec "${broker#path=}_sub" -h 127.0.0.1 -t home/circadian/day -q 1'''
    while True:
        # A remote PTY sends SIGHUP on disconnect. Without it an idle subscriber
        # survives until its next write, leaking broker sockets after restarts.
        with sp.Popen(['ssh', '-F', '/dev/null', '-tt', '-oBatchMode=yes', '-oIdentitiesOnly=yes',
                       '-i', str(Path.home()/'.config/secrets/ssh/fleet_ed25519'),
                       '-oHostKeyAlias=t470', '-oStrictHostKeyChecking=yes',
                       '-oUserKnownHostsFile='+os.environ['CIRCADIAN_HOSTS'],
                       '-oConnectTimeout=8', '-oServerAliveInterval=15', '-oServerAliveCountMax=2',
                       'gusjengis@100.70.167.46', remote], stdout=sp.PIPE, text=True) as proc:
            for line in proc.stdout:
                try:
                    parse(line)
                except ValueError:
                    continue
                save(cache, line.strip())
                changed.set()
        time.sleep(30)


def main():
    state.mkdir(parents=True, exist_ok=True)
    threading.Thread(target=subscribe, daemon=True).start()
    # Ignore the legacy fixed-time profile for this managed instance only.
    sun = sp.Popen(['hyprsunset', '--identity'], env=dict(os.environ, XDG_CONFIG_HOME='/var/empty'))
    try:
        previous = None
        while sun.poll() is None:
            changed.clear()
            if cache.exists():
                now = datetime.now()
                rise, span, data = parse(cache.read_text())
                current = target(lighting_seconds(now, data), rise, span, data)
                if current != previous:
                    phase, kelvin, gain = current
                    if not previous or previous[0] != phase:
                        save(phase_file, phase)
                        sp.run(['wallpaperctl', 'restore'], timeout=30)
                    temp = ['identity'] if kelvin == 6500 else ['temperature', str(kelvin)]
                    if all(sp.run(['hyprctl', 'hyprsunset', *args], stdout=sp.DEVNULL).returncode == 0
                           for args in (temp, ['gamma', str(gain)])):
                        previous = current
                        print(phase, kelvin, gain, flush=True)
            changed.wait(30)
    finally:
        sun.terminate()
        sun.wait()
    raise SystemExit(1)


if __name__ == '__main__':
    main()
