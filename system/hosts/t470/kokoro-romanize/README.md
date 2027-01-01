# Speech-only Japanese/Chinese romanization

`server.py` loads the digest-pinned upstream Kokoro server and extends its shared
`clean_text` function. Both Wyoming streaming sentences and ordinary synthesis
are romanized before inference/cache lookup. Displayed Home Assistant text is
untouched. Alpha now owns the service through
`system/hosts/alpha/kokoro_tts.nix`, using British male `bm_george` at the existing
1.2 speed. This directory remains the shared pronunciation adapter source.

`server.py` also subclasses the upstream engine at its phoneme-batching boundary.
Upstream can emit an empty batch followed by a clause longer than its 510-phoneme
context, which inference silently truncates. `chunking.py` filters empty batches
and splits oversized ones at whitespace (hard-splitting a single oversized word).
Every non-whitespace phoneme is retained, and both ordinary and streamed synthesis
use the same bounded batches. The upstream 5,000-character one-shot request guard
is unchanged; this fix targets inference-batch truncation, not unlimited requests.

Japanese uses local pykakasi Hepburn rōmaji; Mandarin uses local pypinyin without
tone marks. Nix vendors dictionaries and pure-Python dependencies, so startup and
conversion require no downloads or cloud requests. wrapt's Python fallback avoids
depending on the image matching Nix's Python ABI.

## Language ambiguity

Han-only text cannot reliably distinguish Japanese from Chinese. **Japanese is
the user's chosen default**, including kanji-only artist names. A preceding
`Chinese`, `Mandarin`, or `pinyin` label in the same sentence selects Mandarin;
`Japanese` or `rōmaji` switches back. Kana-bearing runs always use Japanese.
Unlabelled Chinese names therefore receive Japanese readings. Proper names and
rare characters can still need pronunciation overrides; dictionary readings are
not guaranteed, and an English voice only approximates native pronunciation.

## Verification

Run `python3 -m unittest discover -s <this-directory> -p test_romanize.py -v` with pykakasi and pypinyin
on `PYTHONPATH`. Inside the image this additionally verifies the actual upstream
cleanup integration. Verify ordinary and chunked Wyoming synthesis after image
upgrades; recheck that both paths still call `clean_text`. `test_wyoming.py` runs
five live checks against port 10210: original CJK and romanized inputs must return
identical nonempty audio, including names split across streaming chunks. It
generates audio without playing it.

`test_chunking.py` covers exact limits, oversized words, whitespace boundaries,
and the real upstream splitter and asynchronous audio stream without loading a
model. Run it inside the pinned image to include the integration checks.
Set `TTS_HOST=100.104.249.35` for live tests from HA or another client against
Alpha. Do not run them inside the Kokoro container against its own published
address: Docker hairpin routing is not the HA-to-Alpha network path.

## Alpha migration (January 1, 2027)

Kokoro uses the same immutable image and bundled models, CPU inference, and local
pronunciation dependencies. Docker publishes Wyoming only on Alpha's Tailscale
address `100.104.249.35:10210`, never the LAN/public wildcard. HA's existing Wyoming
entry is reconfigured through its supported flow; `tts.kokoro`, the shared
pipeline ID, satellites, and wake settings are preserved. The pipeline voice is
also explicitly changed to `bm_george`, since it overrides the server default.

Rollback: start the retained T470 Kokoro unit, reconfigure the same Wyoming entry
to `127.0.0.1:10210`, and set the shared pipeline voice back to `af_heart`.
T470's previous integration data and pipeline settings are archived under
`/var/backups/kokoro-alpha/20270101/`. Do not restore entire HA storage files over
newer unrelated changes. The old image remains available; no model/data purge.

Migration verification: 19 offline image tests and five live CJK audio-equality
checks passed, including the real upstream asynchronous streaming boundary.
A 199-word unpunctuated request
generated 46.32 seconds of George audio; Parakeet recovered its final
`blue lantern` phrase. Same-text Heart timing improved from 3.39 to 1.79 seconds
for first audio and 14.42 to 7.16 seconds overall, without a zero-prebuffer
underrun. George produced first audio in 1.70 seconds with no measured underrun.
HA's actual TTS pipeline generated and served decodable audio after T470's old
container was stopped. These checks do not establish long-term acoustic dropout
reliability; the user will report any recurrence.

## Historical scoped deployment (December 17, 2026)

Built the Nix-generated Kokoro unit only, then copied the active immutable
system-units directory with only `podman-kokoro.service` changed. Repointed
`/etc/systemd/system` to that directory, rooted it under
`/nix/var/nix/gcroots/kokoro-romanize-system-units`, and restarted only Kokoro.
This persists across reboot without activating unrelated working-tree changes.
Normal NixOS activation regenerates this directory from `home_assistant.nix`.
Both PC and T470 source configurations include the romanization change.

Immediate deployment rollback: restore `/etc/systemd/system` symlink target to
`/etc/static/systemd/system`, run `systemctl daemon-reload`, and restart
`podman-kokoro.service`. This restores the current NixOS generation's units.

Rollback: remove the Kokoro romanization volume, environment, entrypoint option,
and script argument from `home_assistant.nix`, restoring the image's normal
`main.py` entrypoint and `--voice af_heart --speed 1.2` arguments.
