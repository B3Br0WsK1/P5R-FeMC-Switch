"""Создаёт patch.xz: описание готового PATCH1.CPK через куски исходных файлов."""
import argparse
import hashlib
import json
import lzma
import struct
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from femc import Cpk, Sources, unpack

BLOCK = 24
BASE = 0x9E3779B97F4A7C15 | 1
MASK = 2**64 - 1


def powers(value, count):
    result = np.full(count, value, np.uint64)
    result[0] = 1
    return np.multiply.accumulate(result)


def hashes(data):
    """Хеши всех окон длиной BLOCK."""
    array = np.frombuffer(data, np.uint8).astype(np.uint64) + np.uint64(1)
    sums = np.concatenate([np.zeros(1, np.uint64), np.cumsum(array * powers(BASE, len(array)))])
    return (sums[BLOCK:] - sums[:-BLOCK]) * powers(pow(BASE, -1, 2**64), len(array) - BLOCK + 1)


def matches(target, sources):
    """Возвращает пары (источник или None, смещение, длина), покрывающие target."""
    if len(target) < BLOCK:
        return [(None, 0, len(target))]
    keys, owners, offsets = [], [], []
    for index, data in enumerate(sources):
        if len(data) < BLOCK:
            continue
        found = hashes(data)[:: BLOCK // 3]
        keys.append(found)
        owners.append(np.full(len(found), index))
        offsets.append(np.arange(len(found)) * (BLOCK // 3))
    if not keys:
        return [(None, 0, len(target))]
    keys, owners, offsets = map(np.concatenate, (keys, owners, offsets))
    keys, first = np.unique(keys, return_index=True)
    wanted = hashes(target)
    where = np.minimum(np.searchsorted(keys, wanted), len(keys) - 1)
    hits = np.flatnonzero(keys[where] == wanted)
    result, pos, cursor = [], 0, 0
    while True:
        cursor = np.searchsorted(hits, pos)
        if cursor == len(hits):
            break
        hit = int(hits[cursor])
        entry = first[where[hit]]
        owner, offset = int(owners[entry]), int(offsets[entry])
        source = sources[owner]
        if source[offset : offset + BLOCK] != target[hit : hit + BLOCK]:
            pos = hit + 1
            continue
        start = hit
        while start > pos and offset and target[start - 1] == source[offset - 1]:
            start, offset = start - 1, offset - 1
        limit = min(len(target) - start, len(source) - offset)
        a = np.frombuffer(target, np.uint8, limit, start)
        b = np.frombuffer(source, np.uint8, limit, offset)
        length = limit
        for chunk in range(0, limit, 65536):
            different = np.flatnonzero(a[chunk : chunk + 65536] != b[chunk : chunk + 65536])
            if len(different):
                length = chunk + int(different[0])
                break
        if start > pos:
            result.append((None, pos, start - pos))
        result.append((owner, offset, length))
        pos = start + length
    if pos < len(target):
        result.append((None, pos, len(target) - pos))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("femc", "voice", "mognet", "game", "result"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--output", default="patch.xz")
    args = parser.parse_args()
    sources = Sources(args.femc, args.voice, args.mognet, args.game)
    result = Cpk(args.result)

    by_name, by_hash = defaultdict(list), {}
    for kind, folder in sources.folders.items():
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                name = f"{kind}:{path.relative_to(folder).as_posix()}"
                by_name[path.name.upper()].append(name)
                by_hash.setdefault(hashlib.sha256(path.read_bytes()).digest(), name)
    speech = [n for names in by_name.values() for n in names if n.startswith("voice:") and n.endswith(".adx")]
    costumes = [n for names in by_name.values() for n in names if n.startswith("femc:Costumes/") and n.lower().endswith(".gmd")]
    music = [n for names in by_name.values() for n in names if n.startswith("femc:") and n.lower().endswith((".adx", ".hca"))]

    names, ops, literals, report = {}, [], bytearray(), []

    def emit(name, offset, length, data=b""):
        if name is None:
            literals.extend(data)
        ops.append((0 if name is None else 1 + names.setdefault(name, len(names)), offset, length))

    def cover(data, candidates, label):
        loaded, fresh = [sources.read(name) for name in candidates], 0
        for owner, offset, length in matches(data, loaded):
            if owner is None:
                emit(None, 0, length, data[offset : offset + length])
                fresh += length
            else:
                emit(candidates[owner], offset, length)
        report.append((fresh, len(data), label))

    # Содержимое Mognet лежит в готовом архиве одним блоком, сдвинутым из-за выросшего оглавления.
    shifts = Counter(result.files[k][0] - offset for k, (offset, _) in sources.mognet.files.items() if k in result.files)
    shift = shifts.most_common(1)[0][0]
    pos, layout = 0, sorted((offset, size, key) for key, (offset, size) in result.files.items() if size)
    for number, (offset, size, key) in enumerate(layout + [(result.size, 0, None)]):
        if number % 100 == 0:
            print(f"{number} из {len(layout)}, новые данные: {len(literals)}", flush=True)
        gap = result.read(pos, offset - pos)
        inside = pos >= shift and offset - shift <= sources.mognet.size
        if gap and inside and sources.mognet.read(pos - shift, len(gap)) == gap:
            emit("mognet:", pos - shift, len(gap))
        elif gap:
            emit(None, 0, len(gap), gap)
            report.append((len(gap), len(gap), "служебные таблицы"))
        pos = offset + size
        if key is None:
            break
        data = result.read(offset, size)
        if key in sources.mognet.files:
            start, length = sources.mognet.files[key]
            if sources.mognet.read(start, length) == data:
                emit("mognet:", start, length)
                continue
        same = by_hash.get(hashlib.sha256(data).digest())
        if same:
            emit(same, 0, size)
            continue
        candidates = [f"mognet:{key}"] if key in sources.mognet.files else []
        candidates += [f"game:{key}"] if key in sources.game else []
        named = list(by_name[Path(key).name.upper()])
        if "/C0001_1" in key and key.endswith(".GMD"):
            named += costumes
        candidates += named
        if key.endswith((".000", ".001")):
            candidates += ["cutin:" + name for name in named]
        elif key.endswith((".GMD", ".DDS", ".BIN", ".EPL", ".SPD")):
            candidates += [f"{mode}:{name}" for mode in ("model", "half", "box") for name in named]
            if not key.endswith((".GMD", ".EPL")):
                candidates += ["encode:" + name for name in candidates if name.startswith(("femc:", "mognet:"))]
        if key.startswith("SOUND_J/"):
            candidates += speech
        elif "/SOUND/" in key:
            candidates += music
        cover(data, candidates, key)

    header = json.dumps(
        {
            "size": result.size,
            "sha256": hashlib.sha256(result.read(0, result.size)).hexdigest(),
            "sources": list(names),
            "ops": len(ops),
        },
        ensure_ascii=False,
    ).encode()
    body = struct.pack("<I", len(header)) + header
    body += b"".join(struct.pack("<HII", *op) for op in ops) + literals
    Path(args.output).write_bytes(lzma.compress(body, preset=9))
    print("Куски:", len(ops), "новые данные:", len(literals), "патч:", Path(args.output).stat().st_size)
    for fresh, size, label in sorted(report, reverse=True)[:900]:
        print(f"{fresh:>10} из {size:>10}  {label}")


if __name__ == "__main__":
    main()
