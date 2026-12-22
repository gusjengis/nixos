import ast
import pathlib
import unittest

from romanize import romanize
from server import load_server


class RomanizationTests(unittest.TestCase):
    def test_english_unchanged(self):
        text = "Playing Mac DeMarco's album, volume 42%. Café!"
        self.assertEqual(romanize(text), text)

    def test_kana_and_kanji(self):
        self.assertEqual(romanize("Playing 宇多田ヒカル now."), "Playing utada hikaru now.")
        self.assertEqual(romanize("きゃりーぱみゅぱみゅ"), "kyariipamyupamyu")
        self.assertEqual(romanize("カネコアヤノ"), "kanekoayano")
        self.assertEqual(romanize("ﾋｶﾙ"), "hikaru")

    def test_han_only_defaults_to_japanese(self):
        self.assertEqual(romanize("Playing 東京事変."), "Playing toukyou jihen.")

    def test_explicit_chinese_simplified_and_traditional(self):
        self.assertEqual(romanize("Chinese artists 周杰伦 and 鄧麗君."),
                         "Chinese artists zhou jie lun and deng li jun.")

    def test_kana_overrides_chinese_context(self):
        self.assertEqual(romanize("Chinese 周杰伦 and カネコアヤノ"),
                         "Chinese zhou jie lun and kanekoayano")

    def test_language_hint_does_not_leak_into_next_sentence(self):
        self.assertEqual(romanize("Chinese 周杰伦. 東京事変"),
                         "Chinese zhou jie lun. toukyou jihen")

    def test_last_language_label_wins(self):
        self.assertEqual(romanize("Chinese 周杰伦 and Japanese 東京事変"),
                         "Chinese zhou jie lun and Japanese toukyou jihen")

    def test_adjacent_english_is_separated(self):
        self.assertEqual(romanize("playヒカルnow"), "play hikaru now")

    def test_other_scripts_unchanged(self):
        self.assertEqual(romanize("Björk 한글 العربية"), "Björk 한글 العربية")


class UpstreamIntegrationTests(unittest.TestCase):
    """Run in the image to prove both actual Wyoming paths share this hook."""

    @unittest.skipUnless(pathlib.Path("/app/src/main.py").exists(), "requires Kokoro image")
    def test_shared_cleanup(self):
        server = load_server()
        self.assertEqual(server.clean_text("**Playing 東京事変.**"), "Playing toukyou jihen.")
        tree = ast.parse(pathlib.Path("/app/src/main.py").read_text())
        for method in ("_stream_sentence", "_handle_synthesize"):
            node = next(n for n in ast.walk(tree)
                        if isinstance(n, ast.AsyncFunctionDef) and n.name == method)
            self.assertTrue(any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                                and n.func.id == "clean_text" for n in ast.walk(node)))


if __name__ == "__main__":
    unittest.main()
