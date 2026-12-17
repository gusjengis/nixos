"""Read HA bedtime; submit it through the existing schedule arbitration."""
import datetime as dt
import json
import subprocess
import sys


# Read the recorder's latest committed helper state, without HA credentials or
# modifying HA configuration. Its normal commit delay is a few seconds.
QUERY = """
import json
import sqlite3
connection = sqlite3.connect('file:/config/home-assistant_v2.db?mode=ro', uri=True)
with connection:
    values = {}
    for key, entity in [('sleep_time', 'input_datetime.sleep_time'),
                        ('wind_down_duration', 'input_number.circadian_wind_down_duration')]:
        row = connection.execute(
            'SELECT s.state FROM states s JOIN states_meta m ON s.metadata_id=m.metadata_id '
            'WHERE m.entity_id=? ORDER BY s.state_id DESC LIMIT 1',
            (entity,),
        ).fetchone()
        if row is None:
            raise ValueError(f'{entity} has no recorded state')
        values[key] = row[0]
print(json.dumps(values))
"""


def bedtime(value, wind_down_duration):
    sleep = dt.time.fromisoformat(value.strip())
    if sleep.tzinfo is not None:
        raise ValueError('Expected a local sleep time')
    duration = float(wind_down_duration)
    if not duration.is_integer() or not 0 <= duration <= 480:
        raise ValueError('Expected wind-down duration in whole minutes (0–480)')
    minute = (sleep.hour * 60 + sleep.minute - int(duration)) % (24 * 60)
    return f'{minute // 60:02d}:{minute % 60:02d}'


def sync(reader, python, policy, run=subprocess.run):
    try:
        result = run(reader, input=QUERY, text=True, capture_output=True,
                     check=True, timeout=20)
        values = json.loads(result.stdout)
        desired = bedtime(values['sleep_time'], values['wind_down_duration'])
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        print(f'Sleep-time sync unavailable; retaining accepted schedule: {error}',
              file=sys.stderr)
        return
    # Never write policy state ourselves. Failed adoption leaves the accepted
    # schedule intact and is retried on the next reconciliation.
    result = run([python, policy, 'adopt', desired], check=False)
    if result.returncode:
        print('Sleep-time change not accepted; retaining accepted schedule.',
              file=sys.stderr)


if __name__ == '__main__':
    sync(sys.argv[3:], sys.argv[1], sys.argv[2])
