"""Собирает мод для Switch из твоей копии игры, русификатора Mognet и мода FeMC."""
import argparse
import hashlib
import json
import lzma
import struct
import sys
import tempfile
import zipfile
from pathlib import Path

from femc import Sources
from check_repeats import check as check_repeats


def find_folder(root, marker):
    """Папка мода может лежать в архиве на любой глубине."""
    for path in sorted(Path(root).rglob(marker)):
        return path.parent
    sys.exit(f"В папке {root} нет {marker}. Проверь, что архив распакован целиком.")


def apply_patch(patch, sources, output):
    body = lzma.decompress(Path(patch).read_bytes())
    size = struct.unpack_from("<I", body)[0]
    header = json.loads(body[4 : 4 + size])
    ops = struct.iter_unpack("<HII", body[4 + size : 4 + size + 10 * header["ops"]])
    literal = 4 + size + 10 * header["ops"]
    digest, written, shown = hashlib.sha256(), 0, -1
    with open(output, "wb") as file:
        for source, offset, length in ops:
            if source:
                name = header["sources"][source - 1]
                try:
                    data = sources.read(name)[offset : offset + length]
                except (KeyError, FileNotFoundError):
                    sys.exit(f"\nНе найден исходный файл {name}. Проверь версии из README.")
            else:
                data = body[literal : literal + length]
                literal += length
            file.write(data)
            digest.update(data)
            written += len(data)
            percent = written * 100 // header["size"]
            if percent != shown:
                shown = percent
                print(f"\rСборка: {percent}%", end="", flush=True)
    print()
    if digest.hexdigest() != header["sha256"]:
        Path(output).unlink()
        sys.exit("Контрольная сумма не совпала. Проверь версии игры, русификатора и мода из README.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True, help="папка romfs игры, внутри которой лежат файлы CPK")
    parser.add_argument("--mognet", required=True, help="архив русификатора Mognet 3.01.12 для Switch (.zip)")
    parser.add_argument("--femc", required=True, help="распакованный мод P5R Female Protagonist 1.2.29")
    parser.add_argument("--voice", required=True, help="распакованная японская озвучка мода 1.1.8")
    parser.add_argument("--output", default="output", help="куда сохранить готовую папку atmosphere")
    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.mognet) as archive, tempfile.TemporaryDirectory(dir=output) as temp:
        files = [name for name in archive.namelist() if name.endswith((".CPK", ".ips"))]
        cpk = next((name for name in files if name.endswith("/PATCH1.CPK")), None)
        if not cpk:
            sys.exit("В архиве русификатора нет PATCH1.CPK. Нужна версия для Switch (_ns.zip).")
        archive.extract(cpk, temp)
        sources = Sources(
            find_folder(args.femc, "P5REssentials"),
            find_folder(args.voice, "P5REssentials"),
            Path(temp) / cpk,
            args.game,
        )
        target = output / cpk
        target.parent.mkdir(parents=True, exist_ok=True)
        apply_patch(Path(__file__).with_name("patch.xz"), sources, target)
        check_repeats(target)
        for name in files:
            if name.endswith(".ips"):
                archive.extract(name, output)
    print(f"Готово. Скопируй папку {output / 'atmosphere'} в корень карты памяти.")


if __name__ == "__main__":
    main()
