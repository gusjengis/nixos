"""Read HA bedtime; submit it through the existing schedule arbitration."""
import datetime as dt
import subprocess
import sys


# Read the recorder's latest committed helper state, without HA credentials or
# modifying HA configuration. Its normal commit delay is a few seconds.
QUERY = """
import sqlite3
connection = sqlite3.connect('file:/config/home-assistant_v2.db?mode=ro', uri=True)
row = connection.execute(
    'SELECT s.state FROM states s JOIN states_meta m ON s.metadata_id=m.metadata_id '
    'WHERE m.entity_id=? ORDER BY s.state_id DESC LIMIT 1',
    ('input_datetime.sleep_time',),
).fetchone()
if row is None:
    raise ValueError('Sleep time has no recorded state')
print(row[0])
"""


def bedtime(value):
    sleep = dt.time.fromisoformat(value.strip())
    if sleep.tzinfo is not None:
        raise ValueError('Expected a local sleep time')
    minute = (sleep.hour * 60 + sleep.minute - 30) % (24 * 60)
    return f'{minute // 60:02d}:{minute % 60:02d}'


def sync(reader, python, policy, run=subprocess.run):
    try:
        result = run(reader, input=QUERY, text=True, capture_output=True,
                     check=True, timeout=20)
        desired = bedtime(result.stdout)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print(f'Sleep-time sync unavailable; retaining accepted schedule: {error}',
              file=sys.stderr)
        return
    # Never write policy state ourselves. Rejected late changes leave the
    # accepted schedule intact and are retried on the next reconciliation.
    result = run([python, policy, 'adopt', desired], check=False)
    if result.returncode:
        print('Sleep-time change not accepted; retaining accepted schedule.',
              file=sys.stderr)


if __name__ == '__main__':
    sync(sys.argv[3:], sys.argv[1], sys.argv[2])
