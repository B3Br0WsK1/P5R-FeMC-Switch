"""Проверка рода в обращениях, ответах и мыслях героини (Mognet 3.01.12)."""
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

# Только блоки мыслей и уведомлений. У реплик без имени бывают и другие авторы.
THOUGHT = re.compile(
    r"^(?:MND_SET_INTERIOR\d+|MND_THISDVD_|SYS_BOOKEND|SYSTEM_GET_|PARAM_UP|MSG_NOT_SELECT_PARA|MSG_MOVIE\d+_MIND|"
    r"MSG_SPOT_|MSG_ERROR_SPOT_|MSG_READ_BOOK_|MSG_DVD_|MSG_GAME_ALL_CLEAR|"
    r"MSG_JIGOKU_GAME_RESULT|MSG_GAMBLE_TUTORIAL|MSG_RUMOR_STUDY|MSG_EATPARAMLOCK|"
    r"MSG_BUY_SET|MSG_SHOP_(?:AMAZONES|YAMINET)|MSG_INTERIOR_START|MSG_GOTO_OUT_NG|"
    r"BED_(?:TIME|CHECK|SLEEP|MES|B_DAY)|EX_FREEZER_|DELI_BOX_|(?:TABLE|FLOOR|SHELF)_CLEAN_)",
    re.I,
)
# Без подлежащего проверяем только начало фразы. «Он получил» не относится к героине.
FIRST_PERSON = re.compile(
    r"(?:\bя |^[.!,? ]*)(?:(?:бы|не|уже|ещё|очень|слишком|просто|вдруг|внезапно|лучше|многое|"
    r"тут|здесь|действительно|раньше|только|сегодня|изрядно|как-то) ){0,3}"
    r"(?:мог|смог|должен|готов|сам|уверен|рад|устал|был|сделал|купил|взял|забыл|"
    r"проч[её]л|прочитал|читал|смотрел|посмотрел|закончил|прош[её]л|получил|наш[её]л|стал|помогал|"
    r"научился|насладился|понял|узнал|увидел|услышал|слышал|решил|съел|поел|"
    r"почувствовал|выбрал|отправил|проголодался|заш[её]л|справился|наткнулся)\b"
)


def suspect_thought(tokens, label, speaker):
    # В FSCR3030_000_000.BF мысль о просмотренном фильме использует индекс 0.
    dvd = label == "MND_ThisDVD_END" and speaker == 0
    if not dvd and (speaker != 0xFFFF or not THOUGHT.match(label)):
        return False
    return bool(FIRST_PERSON.search(decode(tokens)))
