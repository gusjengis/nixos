# Native desktop Assist satellite

`assistSatellite.enable` runs Open Home Foundation Linux Voice Assistant 2.2.1
using the ESPHome protocol. The image is digest-pinned. It uses the desktop
PipeWire/PulseAudio user services; no audio hardware is passed into the container.

## Desktop-independent operation

Satellite, Sendspin and duck helper start from `default.target` in `voice.slice`, without
`PartOf=graphical-session.target`. PipeWire, PulseAudio compatibility and
WirePlumber already run outside the graphical login's session scope. On PC,
NixOS enables user lingering and static `audio` group membership, so the user
manager and hardware access survive logout and start at boot. Newly added group
membership requires a fresh user manager (normally a reboot); restarting only
PipeWire does not update the manager's inherited groups.

PC pins voice output to the physical MONOLITH sink through
`assistSatellite.speaker`, bypassing EasyEffects. Voice streams use
`application.id=org.home-assistant.voice` and `node.name=home-assistant-voice`;
Sendspin's native PipeWire/ALSA stream uses `org.sendspin.cli` and
`sendspin-speaker`. Home Manager excludes only voice from EasyEffects and removes
the former Sendspin exclusions, retaining unrelated exclusions and EQ settings.
Music passes through the existing effects preset while EasyEffects is running.
The PC's EasyEffects user service belongs to `voice.slice`, not the frozen
desktop scope. It starts/stops with the graphical session; Sendspin retains its
explicit physical target as the fallback when effects stop at logout.
Preset loading cannot replace the voice exclusions. Reload EasyEffects after
initially updating exclusions so its running process adopts them.

Sendspin keeps the same pairing/settings directory, Music Assistant player,
MPRIS identity and desktop controls. `--hardware-volume false` separates music
volume/mute from desktop hardware volume/mute; the existing MPRIS volume slider
still controls player gain. Desktop system-volume keys still control hardware.

PC's `sessionSchedule.voiceAudio` keeps nighttime display/input restrictions and
graphical-session cgroup freezing unchanged. Instead of globally muting the
speaker, the policy starts `assist-night-audio.service`, which soft-mutes desktop
playback streams (including new streams), exempting both voice and Sendspin.
The bedtime player pause also excludes Sendspin. Temporary muting uses native
PipeWire `softMute`, not the ordinary Pulse mute that WirePlumber saves across
stream/app restarts. Disappearing streams therefore cannot leave a saved mute
behind; surviving streams regain their original soft-mute state when morning
input thaws the desktop. User-selected mute/volume is never changed. It never unmutes the hardware or microphone;
an intentional hardware mute remains respected. Failed guard startup falls back
to the previous global sink mute. Other machines keep their original policy.
Guard implementation/tests and materialized-policy patch live beside
`system/modules/session-policy/default.nix`.

Verified with the real desktop scope frozen: physical-sink music samples remain
nonzero, MPRIS pause/resume/volume still work, replacement music streams remain
exempt, guard restart leaves music and hardware state unchanged, and morning
cleanup removes temporary desktop muting. An isolated tone/monitor test checks
actual silence/restoration and stream replacement rather than service status alone.

## What works

- Local **Alexa** wake word (openWakeWord) and local **stop** word.
- Say **Alexa** again during a spoken reply or voice announcement to cut it
  off and start listening for a new request. A pending follow-up is cancelled.
  Wake detection stays blocked during capture/thinking and until HA closes the
  preceding run. Ordinary **stop** behavior and automatic follow-ups are unchanged.
- Wake-triggered requests prepend the last **1.5 seconds** of microphone audio,
  including the detection block, then continue with live audio without duplication.
  This permits commands to start before wake detection; it does not fix a missed
  detection. The Assist speech bridge discards everything through the first
  standalone **Alexa** in Parakeet's transcript before returning it to HA, including
  following whitespace/punctuation: “Oh Alexa, what time is it?” becomes “what time
  is it?”. Matching is case-insensitive; the rest of the command, including any
  later Alexa, remains intact. Text without a standalone Alexa is unchanged, as
  are possessives, compounds and names such as Alexandra. This deliberately also
  cuts prefixes such as “ask Alexa”; the bridge has no wake/follow-up context.
  Alpha's general Parakeet endpoint and desktop dictation are not changed.
  A transcript ending at the wake word becomes empty.
- Native HA speech pipeline, timer list, alarm sound and dismissal.
- `assist_satellite.announce`, `start_conversation`, and the satellite media
  player's audio playback/announcements.
- Shift + dictation retains hold-to-talk. Its requests carry the native
  satellite identity; replies use the satellite's announcement output.
- Existing Sendspin service, stable MPRIS identity, QuickShell controls and
  media keys remain unchanged. A separate helper ducks only Sendspin's local
  audio stream during speech/alarms, then restores its channel volumes.

HA's preferred pipeline uses `stt.parakeet` and local `tts.kokoro`.
`assistSpeechBridge.enable` on T470 exposes Alpha's existing Parakeet HTTP API
as a loopback-only Wyoming STT service on port 10300. The T470 user has linger
enabled so that this headless user service survives logout and starts at boot.
Kokoro runs on T470's CPU, exposed only on loopback port 10210 through Wyoming.
The initial voice is `af_heart` (upstream's highest English grade, A), with speech
speed set to 1.2. Model files are included in the digest-pinned container; speech
synthesis needs no cloud service. Deployment and speed live in
`system/hosts/t470/home_assistant.nix`; voice selection lives in HA's Assist
pipeline and can be changed later without replacing the service.

To tune later: change `tts_voice` in **Settings → Voice assistants → Home
Assistant** (`af_bella` is another strong English option). Change the container's
`--speed` argument in the T470 Nix module and rebuild T470 to adjust pace. The
container default is also `af_heart`, so direct `tts.speak` calls without an
explicit voice use the same preset. The desktop hold-to-talk fallback uses
`tts.kokoro` as well. No Wyoming TTS port is opened to the LAN or tailnet.

For rollback, re-add Google Translate TTS and select it in the Assist pipeline;
restore the desktop `ASSIST_TTS` value if its non-satellite fallback is needed.
Keep Kokoro available until the replacement pipeline has been tested.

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

New satellites default to **Alexa (OWW)**. Existing satellites retain the word
stored in preferences: choose **Alexa (OWW)** in the HA device's Wake word select
once to switch. The PC has been switched; the custom Computer model remains
available for rollback. Do not leave Computer active in the second slot if the
goal is to stop waking on that ordinary word.

Reply interruption uses `wake-interrupt.patch` against the exact source revision
of the pinned image. Nix fetches and hashes the two original Python files, applies
the patch followed by `wake-buffer.patch`, and mounts those files read-only into
the container. Other pipeline
variants retain upstream gating. Remove the two mounts to roll back; update source
revision/hashes and rerun interruption tests when changing the image. Wake-word
recognition during playback still depends on microphone/speaker placement; speaker
audio saying “Alexa” can also trigger it (no new echo cancellation is added).

The buffer patch reuses upstream `wake_word_audio.py` helpers, without enabling
the Voice Support integration or its restricted wake-word verifier. Audio stays
in bounded memory until a wake event, never an idle recording on disk. It is
cleared on mute, disconnect/reset, stop and conversation completion. Buffering
also runs while replies are interruptible, so a new wake command can interrupt
without clipping its start. Button starts and automatic follow-ups do not replay
old audio. The chime is unchanged and can still enter the microphone acoustically.
Remove only the `wake-buffer.patch` application and rebuild to roll back buffering
while retaining reply interruption. Remove both mounts to restore upstream code.

Controlled timing probe (Kokoro-generated Alexa + command, synthesis padding
trimmed): microWakeWord at its default 0.9 cutoff detected 127 ms into the command
with an 80 ms gap and missed that zero-gap sample. Alexa openWakeWord at its
stored/default 0.7 cutoff detected the zero-gap sample about 79 ms into the
command (and earlier at 0.5). These are synthetic observations, not a universal
accuracy ranking. The pre-roll covers
late detections; no amount of buffering can recover a wake word never detected.
Replaying the controlled microWakeWord run through the actual Alpha Parakeet
endpoint changed "Time is it?" to "Alexa, what time is it?". The zero-gap
openWakeWord run also transcribed "Alexa, what time is it?" with buffering.

Deployed on PC through Home Manager. The user confirmed buffered Alexa commands
work. Earlier synthetic capture routing hit a separate PipeWire stall; temporary
test sinks were removed and webcam capture restored. Do not count the older
Computer live acceptance below as proof of the new buffered Alexa interruption path.

## Relative voice reminders

`ha-reminders.yaml` is installed once in T470's `/config/automations.yaml`.
It applies to any native satellite with exactly one timer-list entity:

> Alexa, remind me in five minutes to check the oven.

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

Say, after **Alexa** (or through hold-to-talk):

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
  successful transcription and upstream failure; removal through the first Alexa
  with preceding speech, case, punctuation and word-boundary coverage, preserving
  subsequent command text and transcripts without a wake word.
- `test_assist.py`: native identity and announcement routing; blank audio text.
- `test_audio_duck.py`: only Sendspin changes; original channel volumes restored.
- `test_wake_interrupt.py`: run in the pinned LVA image with the patched standard
  pipeline mounted. Covers repeat-wake interruption, cancelled/normal follow-ups,
  announcements, mute, capture/thinking gating, run-end ordering, reset, and Stop.
- `test_wake_buffer.py`: run alongside interruption tests with `PYTHONPATH=/app:/tests`.
  Covers bounded pre-roll, both channels, exact replay/live ordering, the detection
  block, delayed chime handoff, mute/reset/stop clearing, barge-in, and unchanged
  button/follow-up capture. Mount this directory at `/tests` and the patched
  standard pipeline at `/app/linux_voice_assistant/pipeline/standard.py`.
- `test_reminders.py`: real HA conversation/script engine, duration validation,
  originating-device requirement, literal reminder text. Run in HA's Python
  environment alongside `ha-reminders.yaml` (isolated temporary HA instance).

Live acceptance exercised synthetic speech through LVA's actual microphone
stream: Computer detection → Parakeet → timer intent → spoken reply → alarm.
Tests used a temporary virtual audio source, then restored the webcam source.

Repeat-wake acceptance also passed on PC: synthetic **Computer, what time is it?**
through the actual capture stream interrupted both a long HA announcement and a
native Qwen story reply (including its pending follow-up), then transcribed and
answered the new query. Original webcam capture restored after both tests.
Nine interruption tests, two push-to-talk tests, and four ducking tests passed.
