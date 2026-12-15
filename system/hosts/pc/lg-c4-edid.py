"""Correct only physical dimensions in PC's captured 42-inch LG C4 EDID."""

import base64
from pathlib import Path
import sys


def correct(original):
    assert len(original) == 512
    assert original[:8] == bytes.fromhex("00ffffffffffff00")
    assert original[8:12] == bytes.fromhex("1e6dcd82")
    assert original[21:23] == bytes([160, 90])
    assert original[126] == 3
    assert all(sum(original[i:i + 128]) % 256 == 0 for i in range(0, 512, 128))

    corrected = bytearray(original)
    # Base EDID uses whole centimetres; detailed timings use millimetres.
    # 42-inch, 16:9 active area is approximately 930 x 523 mm.
    corrected[21:23] = bytes([93, 52])
    changed = {21, 22, 127}
    for offset in (54, 72):
        assert original[offset:offset + 2] != b"\0\0"
        assert original[offset + 12:offset + 15] == bytes.fromhex("408463")
        corrected[offset + 12:offset + 15] = bytes([930 & 255, 523 & 255, 0x32])
        changed.update(range(offset + 12, offset + 15))
    corrected[127] = (-sum(corrected[:127])) % 256

    # Proof: timing values, HDR/audio/VRR blocks and all extensions unchanged.
    assert all(a == b for i, (a, b) in enumerate(zip(original, corrected)) if i not in changed)
    assert corrected[128:] == original[128:]
    assert all(sum(corrected[i:i + 128]) % 256 == 0 for i in range(0, 512, 128))
    return bytes(corrected)


if __name__ == "__main__":
    original = base64.b64decode(Path(sys.argv[1]).read_text())
    output = Path(sys.argv[2])
    output.mkdir(parents=True, exist_ok=True)
    (output / "original.bin").write_bytes(original)
    (output / "lg-c4-42.bin").write_bytes(correct(original))
