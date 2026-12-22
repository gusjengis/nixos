# Speech-only Japanese/Chinese romanization

`server.py` loads the digest-pinned upstream Kokoro server and extends its shared
`clean_text` function. Both Wyoming streaming sentences and ordinary synthesis
are romanized before inference/cache lookup. Displayed Home Assistant text is
untouched. Voice `af_heart`, speed 1.2, and the upstream server remain unchanged.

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

## Scoped deployment (December 17, 2026)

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
