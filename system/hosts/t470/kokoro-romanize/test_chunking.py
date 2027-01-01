import pathlib
import asyncio
import unittest

from chunking import bounded_phonemes


class ChunkingTests(unittest.TestCase):
    def assert_lossless(self, text, limit):
        chunks = list(bounded_phonemes(text, limit))
        self.assertTrue(all(0 < len(chunk) <= limit for chunk in chunks))
        self.assertEqual("".join("".join(chunks).split()), "".join(text.split()))
        return chunks

    def test_short_clause_unchanged(self):
        self.assertEqual(self.assert_lossless("hello world", 510), ["hello world"])

    def test_long_unpunctuated_clause(self):
        self.assert_lossless("the hallway lights are on " * 100, 510)

    def test_single_oversized_word(self):
        self.assert_lossless("a" * 1600, 510)

    def test_exact_limit(self):
        self.assertEqual(self.assert_lossless("a" * 510, 510), ["a" * 510])

    def test_whitespace_boundaries(self):
        self.assertEqual(self.assert_lossless("abc def ghi", 7), ["abc def", "ghi"])
        self.assert_lossless("abc\tdef\n ghi " * 100, 17)

    def test_empty_batch_filtered(self):
        self.assertEqual(list(bounded_phonemes("", 510)), [])

    def test_invalid_limit(self):
        with self.assertRaises(ValueError):
            list(bounded_phonemes("hello", 0))

    @unittest.skipUnless(pathlib.Path("/app/src/main.py").exists(), "requires Kokoro image")
    def test_actual_upstream_batches_are_bounded_and_lossless(self):
        from server import load_server

        server = load_server()
        # No model loading/inference needed to exercise the deployed override.
        model = object.__new__(server.Kokoro)
        for text in ("a" * 991, "hello world " * 200, "hello, world! " * 200, ""):
            chunks = model._split_phonemes(text)
            self.assertTrue(all(0 < len(c) <= 510 for c in chunks))
            self.assertEqual("".join("".join(chunks).split()), "".join(text.split()))

    @unittest.skipUnless(pathlib.Path("/app/src/main.py").exists(), "requires Kokoro image")
    def test_actual_stream_processes_every_long_clause_batch(self):
        import numpy as np
        from server import load_server

        model = object.__new__(load_server().Kokoro)
        processed = []

        def create_audio(phonemes, voice, speed):
            self.assertTrue(0 < len(phonemes) <= 510)
            processed.append(phonemes)
            return np.ones(10, dtype=np.float32), 24000

        model._create_audio = create_audio
        text = "hello world " * 200

        async def consume():
            return [
                audio
                async for audio, _ in model.create_stream(
                    text, np.zeros((511, 1)), is_phonemes=True, trim=False
                )
            ]

        chunks = asyncio.run(consume())
        self.assertEqual(len(chunks), len(processed))
        self.assertGreater(len(chunks), 1)
        self.assertEqual("".join("".join(processed).split()), "".join(text.split()))


if __name__ == "__main__":
    unittest.main()
