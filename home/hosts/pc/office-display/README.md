# Office LG C4 OLED protection

PC-only. No suspend, lock, audio changes, HDMI shutdown, or TV input switching.

- `office-hypridle.service`: normal application inhibition; 180-second timeout.
  Existing `hyprlog` idle/resume logging remains. A separate one-second
  `ignore_inhibit` listener supplies input-only resume; a new video inhibitor
  cannot clear an existing idle latch.
- `office-display.service`: dedicated QuickShell opaque black surface on
  HDMI-A-1 plus `controller.py`. Presence and local idle share one policy.
  Cursor is hidden through Hyprland as well as the overlay's blank cursor.
  Host monitor config gives the overlay order **-10000** (painted last),
  no animations and no workspace blur. Notifications remain underneath it.
- `office-mqtt.service`: SSH local Unix socket to T470's loopback-only broker,
  using the same host-pinned tailnet transport as Legion. No new LAN listener.

## Policy

Daytime vacancy immediately covers the display; ordinary arrival reveals it
only while the input-idle latch is clear. **After 180 seconds idle, even an
exit/re-entry needs keyboard/mouse input.** This also applies if the idle
deadline elapsed while the room was vacant: no unbounded arrival wake window.
Repeated motion never resets the input clock.

Input clears the latch, including before mmWave notices arrival. A subsequent
actual vacant transition blanks again; duplicate vacant context updates do not
cancel the input override. Idle latch survives controller/QML/service restarts
in `$XDG_RUNTIME_DIR/office-display-idle.json`, not across a reboot.

HA supplies retained `pc/office/display/context` (`presence`, `night`).
Controller supplies `pc/office/display/state` with power intent and acknowledged
overlay state. MQTT discovery exposes `sensor.office_display_control`.
Power intent is on during the day, off overnight **when blank**, on for actual
input even overnight. Normal occupancy cannot override an idle latch.

Night matches the kitchen maintenance window: 03:00 to five minutes before HA's
`input_datetime.wake_time` (07:45 fallback). HA controls true standby, never mains
power. TV must stay connected to power for its own compensation routines.
Only HDMI 1 / an already-off TV is managed. Other sources are untouched.

Controller unavailable or surface unacknowledged: HA falls back to standby after
three seconds; missing-output acknowledgment also marks the controller offline.
Local idle control continues if HA/MQTT is disconnected, but network TV power
necessarily depends on HA. Standard media inhibitors may include music apps;
no custom media-type/visibility classification is performed.

## Source and rollback

HA source and isolated-engine tests:
`~/sessions/Smart Home/automations/office-display/`.
Existing automation ID `office_monitor_follows_presence` is replaced in place;
native Wake-on-LAN automation is unchanged. Before-change backup on T470, inside
HA container: `/config/office-display-before-20261220.json`.

For rollback, restore only that automation through HA's automation config API,
remove this host's Nix import and revert its autostart/monitor-rule changes.
Stop `office-display` and `office-hypridle`, then start the previous plain
`hypridle`. Do not restore the entire HA automation file over unrelated changes.
Emergency reveal: `office-display input`. Cursor recovery after an abnormal
compositor/session exit: `hyprctl eval 'hl.config({cursor={invisible=false}})'`.

## Verification (2026-12-20)

- Seven policy tests, including 100 repeated false-arrival cycles.
- 35 isolated actual HA-engine cases: context, standby/wake, unavailable fallback,
  other-input protection, and night/wake boundaries.
- Live QuickShell rendering: captured all 3840×2160 RGB pixels exactly zero,
  including cursor and a newly posted notification.
- Live repeated presence, controller restart persistence, Wayland pointer wake.
- Real production 180-second hypridle rule exercised using compositor forced-idle
  notifications; normal systemd inhibition, no wake on new inhibition, and
  re-arming after inhibitor release all passed.
- Live HA exact configuration readback and `check_config` passed.

Actual overnight compensation cycle and each individual music/video application's
inhibitor behavior remain observational checks, not things this software can
guarantee. `test_live.py` deliberately blanks briefly and restores context/input
in `finally`; needs controller's Python with paho-mqtt plus grim/magick/wlrctl.
