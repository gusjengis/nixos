# Native desktop Assist satellite

`assistSatellite.enable` runs Open Home Foundation Linux Voice Assistant 2.2.1
using the ESPHome protocol. The image is digest-pinned. It uses the desktop
PipeWire/PulseAudio session; no audio hardware is passed into the container.

## What works

- Local **Computer** wake word and local **stop** word.
- Native HA speech pipeline, timer list, alarm sound and dismissal.
- `assist_satellite.announce`, `start_conversation`, and the satellite media
  player's audio playback/announcements.
- Shift + dictation retains hold-to-talk. Its requests carry the native
  satellite identity; replies use the satellite's announcement output.
- Existing Sendspin service, stable MPRIS identity, QuickShell controls and
  media keys remain unchanged. A separate helper ducks only Sendspin's local
  audio stream during speech/alarms, then restores its channel volumes.

HA's preferred pipeline uses `stt.parakeet` and `tts.google_translate_en_com`.
`assistSpeechBridge.enable` on T470 exposes Alpha's existing Parakeet HTTP API
as a loopback-only Wyoming STT service on port 10300. The T470 user has linger
enabled so that this headless user service survives logout and starts at boot.
TTS still uses Google's existing service; this is not an offline voice stack.

## Another machine

Enable the module in its Home Manager host configuration, with a unique name,
locally administered MAC identity, and microphone:

```nix
assistSatellite = {
  enable = true;
  name = "Bedroom Voice Assistant";
  macAddress = "02:48:41:00:00:02";
  microphone = "<PulseAudio source name>";
};
```

Prerequisites: Docker access, Tailscale, and a running user PipeWire/PulseAudio
session. Only the ESPHome API is published on the machine's Tailscale IPv4
address (6053), with Noise encryption. The unauthenticated peripheral API is
published on host loopback only (6055); it is not exposed to the LAN/tailnet.

Add an ESPHome integration in HA using the machine's Tailscale address:6053.
Read its encryption key from
`~/.local/state/assist-satellite/configuration/encryption.key` (private;
never commit it). Assign the new device to its room. Enable **Allow the device
to perform Home Assistant actions** for timer-list reconciliation.

For hold-to-talk, also set `deviceId` to the new HA device registry ID and
`entityId` to its `assist_satellite.*` entity. PC currently uses
`assist_satellite.pc_voice_assistant` in Office, separate from `media_player.pc_4`
(the existing Sendspin music player).

Preferences, downloaded models and native timer information live in
`~/.local/state/assist-satellite/`; changing wake-word sensitivity in HA survives
service restarts. The `threshold` option seeds the custom model's default;
change the HA sensitivity entity for an already configured satellite.

## Relative voice reminders

`ha-reminders.yaml` is installed once in T470's `/config/automations.yaml`.
It applies to any native satellite with exactly one timer-list entity:

> Computer, remind me in five minutes to check the oven.

Durations: seconds, minutes or hours, up to one week. Numeric amounts, decimal
amounts and basic English numbers through ninety-nine are supported. Reminder
text is stored as timer data, never interpreted as a second command. At expiry
HA announces the reminder on its originating satellite and removes that timer,
dismissing its alarm. Ordinary timers are left alone.

These are relative reminders, not a calendar/recurring-reminder assistant.
Spoken reminder delivery requires HA to be connected; LVA's local timer
countdown/alarm can survive connection loss, but HA's reminder announcement
automation is not an offline or restart-recovery scheduler.

## Music

Catalog playback already works through Home Assistant's built-in
`HassMediaSearchAndPlay` intent and the existing Music Assistant integration.
No custom conversation automation, LLM, additional integration, or replacement
Sendspin client is needed on the installed HA version.

Say, after **Computer** (or through hold-to-talk):

- "Play Bon Jovi."
- "Play the song Livin' on a Prayer."
- "Play the album Abbey Road."
- "Play the playlist Coding."
- "Play the song Livin' on a Prayer in the office."
- "Pause the music." / "Resume the music." / "Next track."

These are structured Assist commands, not unrestricted conversational requests.
Specifying song, artist, album, or playlist narrows the search. Root search now
prefers available library matches across media types; only an empty library
result falls back to configured providers. Exact saved song titles beat unrelated
artists. Basic "Play Give Me Something by Vulfpeck" requests preserve both title
and artist. Artist playback uses saved music, including songs in saved albums
and static playlists, before provider top tracks. Saving an artist does not
select their entire unsaved discography. See `system/hosts/t470/ha-music-search/`
and `system/hosts/t470/ma-library/` for patches, native preferences, tests, and rollback.

The important persistent HA configuration is:

- The Music Assistant integration is connected to the existing T470 server.
- `media_player.pc_4` (the existing Sendspin endpoint, not the satellite's
  announcement player) is exposed to Assist and its device belongs to Office.
- `assist_satellite.pc_voice_assistant` also belongs to Office, so a request
  without an explicit room uses that room. Search requires a player supporting
  both `SEARCH_MEDIA` and `PLAY_MEDIA`; the announcement player isn't selected.

For another room, assign its Music Assistant player and satellite to the same
HA area and expose that music player to Assist. Avoid multiple eligible music
players in one area unless commands explicitly identify the intended player.
Other rooms have not been enrolled or reassigned by this setup.

These integration, exposure, and room assignments live in HA's `/config`
storage, not the Nix satellite options. Back up the complete HA config volume
(including `.storage`) and Music Assistant's separate `/data` volume, which
holds provider configuration, library, and queues. The T470 server/container
deployment remains declared in `system/hosts/t470/music_assistant.nix`.

Verified on the installed system: artist Bon Jovi, library album Abbey Road,
library playlist Coding, explicit Office targeting, and pause. Synthetic speech
injected into the satellite's actual capture stream verified Computer →
Parakeet → HA search intent → Music Assistant → existing Sendspin audio stream;
MPRIS reported Playing and the correct track. The webcam source was restored
and test playback paused afterward. No service or media key configuration changed.

## Verification

- `test_speech_bridge.py`: Wyoming advertisement, format/buffer bounds,
  successful transcription and upstream failure.
- `test_assist.py`: native identity and announcement routing; blank audio text.
- `test_audio_duck.py`: only Sendspin changes; original channel volumes restored.
- `test_reminders.py`: real HA conversation/script engine, duration validation,
  originating-device requirement, literal reminder text. Run in HA's Python
  environment alongside `ha-reminders.yaml` (isolated temporary HA instance).

Live acceptance exercised synthetic speech through LVA's actual microphone
stream: Computer detection → Parakeet → timer intent → spoken reply → alarm.
Tests used a temporary virtual audio source, then restored the webcam source.
