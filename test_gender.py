"""Regression tests for the standalone Russian text check."""
import unittest

from check_repeats import fingerprint, normalize
from gender import LETTERS, suspect

ENCODE = {char: code for code, char in LETTERS.items()}
ENCODE.update({" ": 32, "\n": 10})


def page(text):
    return b"".join(b"\x83\xa6" if c == "," else bytes([ENCODE[c]]) for c in text) + b"\xf0"


class GenderTests(unittest.TestCase):
    def test_address(self):
        for text in ("Джокер! Ты готов?", "Понял, Джокер?", "Ты\nзаключённый"):
            with self.subTest(text=text):
                self.assertTrue(suspect(normalize(page(text)), False))

    def test_choice_only(self):
        tokens = normalize(page("Я не забыл"))
        self.assertTrue(suspect(tokens, True))
        self.assertFalse(suspect(tokens, False))

    def test_valid(self):
        for text in ("Джокер! Ты готова?", "Поняла, Джокер?", "Ты заключённая", "Я не забыла", "Он готов"):
            with self.subTest(text=text):
                self.assertFalse(suspect(normalize(page(text)), True))

    def test_commands_and_breaks(self):
        original = page("Я забыл")
        wrapped = page("Я\n  забыл")
        wrapped = wrapped[:1] + bytes.fromhex("f2011c01") + wrapped[1:]
        self.assertEqual(fingerprint(original), fingerprint(wrapped))
        self.assertTrue(suspect(normalize(wrapped), True))


if __name__ == "__main__":
    unittest.main()
