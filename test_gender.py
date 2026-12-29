"""Regression tests for the standalone Russian text check."""
import struct
import unittest

from check_repeats import fingerprint, normalize, pages
from gender import LETTERS, suspect, suspect_thought

ENCODE = {char: code for code, char in LETTERS.items()}
ENCODE.update({" ": 32, "\n": 10})


def page(text):
    return b"".join(b"\x83\xa6" if c == "," else bytes([ENCODE[c]]) for c in text) + b"\xf0"


class GenderTests(unittest.TestCase):
    def test_thoughts(self):
        for label, bad, good in [
            ("MSG_MOVIE03_MIND_Book", "Я понял", "Я поняла"),
            ("SYSTEM_GET_ITEM_START01", "Я получил", "Я получила"),
            ("BED_TIME_SUN", "Я очень\nустал", "Я очень устала"),
            ("MND_ThisDVD_END", "Я уже смотрел", "Я уже смотрела"),
            ("MND_ThisDVD_END", "Уже смотрел", "Уже смотрела"),
            ("SYSTEM_GET_ITEM_START01", "Получил", "Получила"),
            ("PARAM_UP1", "Я не смог", "Я не смогла"),
        ]:
            with self.subTest(label=label):
                self.assertTrue(suspect_thought(normalize(page(bad)), label, 0xFFFF))
                self.assertFalse(suspect_thought(normalize(page(good)), label, 0xFFFF))
                self.assertFalse(suspect_thought(normalize(page(bad)), label, 1))
                self.assertFalse(suspect_thought(normalize(page(bad)), "NPC_CHAT", 0xFFFF))

    def test_dvd_speaker_zero(self):
        old = normalize(page("Я уже смотрел этот фильм"))
        self.assertTrue(suspect_thought(old, "MND_ThisDVD_END", 0))
        self.assertFalse(suspect_thought(old, "MND_ThisDVD_START", 0))
        self.assertFalse(suspect_thought(old, "MND_ThisDVD_END", 1))
        self.assertFalse(suspect_thought(normalize(page("Я уже смотрела")), "MND_ThisDVD_END", 0))

    def test_implicit_subject(self):
        dots = b"\x83\xc4" * 3
        prefix = bytes.fromhex("f205fffff141f445040110280101") + dots
        for space in ("", " ", "\n"):
            tokens = normalize(prefix + page(space + "Получил в парке"))
            self.assertTrue(suspect_thought(tokens, "MND_Set_Interior01", 0xFFFF))
            self.assertFalse(suspect_thought(tokens, "MND_Set_Interior01", 3))
            self.assertFalse(suspect_thought(tokens, "NPC_CHAT", 0xFFFF))
        for text in ("Он получил", "Получила", "Я получила", "Подарок получил он"):
            self.assertFalse(suspect_thought(normalize(page(text)), "MND_Set_Interior20", 0xFFFF))

    def test_page_context(self):
        # One anonymous thought followed by a named speaker using the same words.
        text = page("Я устал")
        data = bytearray(48)
        data[8:12] = b"1GSM"
        struct.pack_into(">I", data, 24, 2)
        for i, speaker in enumerate((0xFFFF, 7)):
            offset = len(data) - 32
            struct.pack_into(">II", data, 32 + 8*i, 0, offset)
            data.extend(struct.pack(">24sHHII", b"BED_TIME_SUN", 1, speaker, offset + 36, len(text)))
            data.extend(text)
        rows = list(pages(bytes(data), context=True))
        self.assertEqual(list(pages(bytes(data))), [(0, 1, text), (1, 1, text)])
        self.assertEqual([suspect_thought(normalize(w), label, speaker)
                          for _, _, w, label, speaker, _ in rows], [True, False])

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
