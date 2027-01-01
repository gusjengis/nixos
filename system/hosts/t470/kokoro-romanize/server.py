"""Keep upstream server intact; extend its shared speech cleanup boundary."""

import asyncio
import importlib.util

from romanize import romanize
from chunking import bounded_phonemes


def load_server(path="/app/src/main.py"):
    spec = importlib.util.spec_from_file_location("kokoro_upstream", path)
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    clean_text = server.clean_text
    server.clean_text = lambda text: romanize(clean_text(text))

    class LosslessKokoro(server.Kokoro):
        def _split_phonemes(self, phonemes):
            # Upstream may emit an empty batch followed by an oversized clause.
            # _create_audio silently truncates that clause at the model limit.
            return [
                part
                for batch in super()._split_phonemes(phonemes)
                for part in bounded_phonemes(
                    batch, server.kokoro_onnx.config.MAX_PHONEME_LENGTH
                )
            ]

    server.Kokoro = LosslessKokoro
    return server


if __name__ == "__main__":
    try:
        asyncio.run(load_server().main())
    except KeyboardInterrupt:
        pass
