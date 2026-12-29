"""Проверка старых реплик по всем страницам русификатора без вывода текста."""
import hashlib
import struct
from pathlib import Path

from femc import Cpk
from gender import suspect


def normalize(data):
    # Пропускаем команды, объединяем пробелы и переносы строк.
    text = bytearray()
    i = 0
    while i < len(data):
        c = data[i]
        i += 1
        if c == 240:
            break
        if c > 240:
            i += 2 * (c & 15) - 1
        elif c >= 128:
            text.extend((c, data[i] & 127))
            i += 1
        elif c in (10, 32):
            if text and text[-1] != 255:
                text.append(255)
        elif c > 32:
            text.append(c)
    return bytes(text.rstrip(b"\xff"))


def fingerprint(data):
    return hashlib.sha256(normalize(data)).hexdigest()


def pages(data):
    start = data.find(b"1GSM") - 8
    if start < 0:
        return
    base = start + 32
    count = struct.unpack_from(">I", data, start + 24)[0]
    for i in range(count):
        kind, offset = struct.unpack_from(">II", data, base + i * 8)
        block = base + offset
        n = struct.unpack_from(">H", data, block + 24 + kind * 2)[0]
        if n:
            ptr = block + 28 + kind * 4
            offsets = list(struct.unpack_from(f">{n+1}I", data, ptr))
            offsets[-1] += offsets[0]
            for j in range(n):
                yield i, j + 1, data[base + offsets[j]:base + offsets[j + 1]]


def check(path):
    archive = Cpk(path)
    old = set(Path(__file__).with_name("repeats.sha256").read_text().split())
    if not old:
        raise ValueError("Отсутствуют образцы для проверки повторов")
    failures = []
    total = 0
    for key in archive.files:
        if key.startswith("EN/") and key.endswith((".BF", ".BMD")):
            data = archive.extract(key)
            base = data.find(b"1GSM") + 24
            for i, j, page in pages(data):
                total += 1
                tokens = normalize(page)
                choice = struct.unpack_from(">I", data, base + i * 8)[0] == 1
                if hashlib.sha256(tokens).hexdigest() in old or suspect(tokens, choice):
                    failures.append((key, i, j))
    if not total or failures:
        raise ValueError(f"Проверено страниц {total}, старых реплик {len(failures)}. {failures[:5]}")
    print(f"Проверено страниц {total}. Старых вариантов реплик не найдено.")
