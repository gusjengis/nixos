# Lighting time override

Commands use the existing Assist pipeline's local sentence matching:

- `Set time to 5 PM`: advancing virtual time, 15 minutes by default.
- `Set time to five thirty PM for two hours`: replace the override and its deadline.
- `Restore lighting`: cancel virtual time, clear manual brightness/color holds, and
  reapply current real-time lighting, monitor color/gain, and wallpaper phase.

The Circadian Rhythm dashboard has a target time, default duration, Set time button,
Restore lighting button, and active/remaining-time display. Duration range: 1–1440
minutes. Ambiguous AM/PM-free times use 24-hour notation; `5` means 05:00.

## Ownership and behavior

`circadian.js` owns schedule application and dashboard installation.
`circadian-override.js` generates helpers' consumers, scripts, and voice/expiry
automations. Persistent `input_text.circadian_time_override` holds an atomic JSON
object `{offset, expires}`; `{}` means normal time. The date/time expiry helper
schedules precise expiration, with startup and one-minute catch-up checks. A
queued script serializes set/restore operations and rechecks overdue status so
stale expiry requests cannot clear a replacement override.

Adaptive Lighting's sunrise/sunset are shifted by the inverse virtual-time offset;
the original shared wake/sleep helpers are never changed. Restore explicitly
clears manual-control flags and applies both brightness and color to **on lights
only**. Existing `pause_changed`, external-change detection, and manual override
duration settings remain intact. The separate Adaptive Lighting manual-hold timer
defect is not fixed by this feature.

Retained MQTT `home/circadian/day` carries the original schedule plus override
metadata. `home/features/desktop/wallpaper/circadian.py` applies virtual time only
to display color/gain and wallpaper phase. Cached overrides expire locally even
without HA connectivity. PC, Mac, T480s, and Legion consume this payload.

Temperature, computer lockout, occupancy rules, OS time, and non-lighting schedules
continue using real time. Restore does not turn off lights or change occupancy.

## Apply

From the fleet repository:

```sh
ssh T470 'mkdir -p /tmp/opencode/circadian-time'
scp system/hosts/t470/circadian{,-override}.js T470:/tmp/opencode/circadian-time/
ssh T470 'sudo podman cp /tmp/opencode/circadian-time zone-configurator:/tmp/'
ssh T470 'sudo podman exec -e NODE_PATH=/app/node_modules zone-configurator node /tmp/circadian-time/circadian.js'
```

Copy the changed screen consumer to each fleet repository and restart its existing
user `circadian.service`; no Nix rebuild is required. Preserve any remote edits
before copying. Reapplying the installer preserves helper values and unrelated
dashboard sections, scripts, and automations.

## Verification

- `python -m unittest test_circadian.py` from the wallpaper directory: virtual-time
  advancement, midnight wrap, offline expiry, and corrupt payload rejection.
- `test_circadian_override.js` in zone-configurator: actual HA Jinja parsing for 30
  time/duration cases.
- `test_circadian_shift.py` in homeassistant: 4,608 comparisons against installed
  Adaptive Lighting curves, including midnight-crossing virtual days.
- `test_circadian_startup.py` in homeassistant: isolated HA with deployed scripts;
  expired/active/normal startup and stale-expiry rejection. Device services mocked.
- `test_circadian_live.js` in zone-configurator: **changes live lighting**, verifies
  default/custom durations, off-light preservation, manual red-color restoration,
  invalid input, and actual one-minute expiry; finally restores normal lighting.

Deployment backup: `/config/backups/before-set-time-20261217T045958Z.tar.gz` on HA.
Restore individual affected configuration only; do not overwrite unrelated newer
changes with the entire backup.
