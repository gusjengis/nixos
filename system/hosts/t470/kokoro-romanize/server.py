"""Keep upstream server intact; extend its shared speech cleanup boundary."""

import asyncio
import importlib.util

from romanize import romanize


def load_server(path="/app/src/main.py"):
    spec = importlib.util.spec_from_file_location("kokoro_upstream", path)
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    clean_text = server.clean_text
    server.clean_text = lambda text: romanize(clean_text(text))
    return server


if __name__ == "__main__":
    try:
        asyncio.run(load_server().main())
    except KeyboardInterrupt:
        pass
