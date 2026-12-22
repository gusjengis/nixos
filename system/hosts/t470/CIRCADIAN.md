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
scp system/hosts/t470/circadian{,-override,-light-card}.js T470:/tmp/opencode/circadian-time/
scp system/hosts/t470/daily-target-card.js T470:/tmp/opencode/circadian-time/
ssh T470 'sudo podman cp /tmp/opencode/circadian-time zone-configurator:/tmp/'
ssh T470 'sudo podman cp /tmp/opencode/circadian-time/circadian-light-card.js homeassistant:/config/www/circadian-light-card.js'
ssh T470 'sudo podman cp /tmp/opencode/circadian-time/daily-target-card.js homeassistant:/config/www/daily-target-card.js'
ssh T470 'sudo podman exec -e NODE_PATH=/app/node_modules zone-configurator node /tmp/circadian-time/circadian.js'
```

The installer registers content-hashed Lovelace resources for both preview cards.
No HA restart or Nix rebuild needed.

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

## Morning dawn ramp and aligned daily previews

`input_number.circadian_morning_ramp` controls minutes before wake (default 30,
range 0–120). At 07:30 wake and 30 minutes, bedroom lights turn on at 07:00 and
reach daytime brightness at 07:30. The original wake-time turn-on remains as a
fallback. Blinds, motion rules, shared wake/sleep helpers, and temperature
controls are unchanged. Screens use configured daytime brightness and colour
immediately at wake; warming/dimming fades apply only in the evening/night.

The existing two Adaptive Lighting profiles use morning settings from ramp start
until the midpoint between virtual wake and sunset:

- Overheads: night minimum → daytime maximum before wake.
- Lamps: 1% → configured lamp level before wake.
- Both: 4000 K throughout the pre-wake brightness ramp and at wake, then Adaptive
  Lighting's solar colour curve gradually reaches configured day white at virtual
  midday (5500 K by default). Morning white is capped at day white if set below
  4000 K. This light-only colour ramp does not affect screens.

At virtual midday, both profiles return to their original evening settings:
overheads fade during the hour before sunset, lamps hold their configured level,
and colour follows Adaptive Lighting's solar curve toward evening white. The
midday change is continuous because both profiles are already at day levels.
These settings affect all managed lights when on; only bedroom lights are
automatically switched on for dawn. Lamps already on at ramp start reset from
their normal fixed level to 1%; lights off before dawn do not flash at that level.

Phase selection follows advancing virtual time, including Set time commands,
startup and expiry/restore. Autonomous template triggers reevaluate each minute.
Physical bedroom turn-on follows real wake time, never virtual time. AL 1.31's
zero-duration interpolation divides by zero, so disabled ramp uses a one-second
post-wake brightness edge instead.

`circadian-light-card.js` renders a single 24-hour strip per profile. White point
sets hue and brightness scales RGB; this is an illustrative preview, not measured
lux or a calibrated display simulation. Hover/touch shows exact schedule values.
It previews the regular real-time schedule, not override time, occupancy or
history. Changes to dashboard tuning update it immediately.

The installer stacks existing daily temperature target, overhead and lamp cards
in one two-column-wide section. All share matching midnight-to-midnight plot
insets and tick positions, including mobile layout. Other thermal controls remain.
All preview ticks, tooltips, schedule labels and lighting status text use
12-hour AM/PM time. Internal entity values and automation protocols remain 24-hour.
HA's user language preferences have `time_format: "12"` for schedule input controls.
Matching gold Wake and blue Sleep dashed markers cross each plot at shared wake
and sleep times. Markers and ticks align across all three cards.

Additional verification:

- `test_circadian_ramp.cjs`: graph model assertions and isolated-test fixtures.
- `test_circadian_ramp.py`: 21,276 comparisons of actual HA-rendered Jinja settings
  and installed AL output against graph samples, including exact boundaries,
  zero ramp, midnight-crossing schedules and shifted virtual clocks.
- `test_circadian_ramp_live.cjs`: **changes virtual lighting**, checks seven
  before/during/after-ramp and evening times, autonomous virtual-midday switch,
  restore, unchanged wake/sleep, and no off lights switched on.
- Headless Chromium: both previews, desktop/mobile, hover readout, no overflow or
  runtime exceptions; three cards and all time ticks align within one CSS pixel.

Pre-deployment backup on HA:
`/config/backups/before-morning-ramp-20261219T223042Z.tar.gz`.
