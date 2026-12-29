"""Проверка согласования в прямых обращениях и ответах игрока (Mognet 3.01.12)."""
import re

LETTERS = dict(zip(
    bytes.fromhex("46 3c 44 55 4c 54 7e 3a 50 42 51 52 4b 56 59 4a 47 48 43 4e 45 41 7b 57 58 49 4f 7d 53 4d 22 3e 5a "
                  "66 2c 64 75 6c 74 60 3b 70 62 71 72 6b 76 79 6a 67 68 63 6e 65 61 5b 77 78 69 6f 5d 73 6d 27 2e 7a"),
    "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя",
))
LETTERS.update({255: " ", 33: "!", 63: "?", 45: "-"})
DIRECT = re.compile(
    r"\bты (?:бездарный |достойный )?заключ[её]нный\b|(?:^|[,.!?] )заключ[её]нный(?=[,.!?]|$)|"
    r"\bджокер(?:-сэмпай)?[!,] (?:ты |будь |ты же |ты не )?(?:осторожен|внимателен|готов|первый|забыл|понял|слышал)\b|"
    r"\b(?:будь (?:предельно )?(?:осторожен|внимателен|готов)|понял|слышал|ты (?:готов|первый|забыл|особенный)), джокер\b"
)
ANSWER = re.compile(r"^(?:(?:но|нет,) )?я (?:ещё |здесь |не )?(?:забыл|обязан|главный|взрослый|несовершеннолетний|хорош|обеспокоен)\b")


def decode(tokens):
    chars = []
    pos = 0
    while pos < len(tokens):
        c = tokens[pos]
        pos += 1
        if 128 <= c < 240 and pos < len(tokens):
            chars.append({(131, 38): ",", (131, 68): "."}.get((c, tokens[pos]), "_"))
            pos += 1
        else:
            chars.append(LETTERS.get(c, "_"))
    return "".join(chars).lower()


def suspect(tokens, choice):
    text = decode(tokens)
    return bool(DIRECT.search(text) or (choice and ANSWER.search(text)))
