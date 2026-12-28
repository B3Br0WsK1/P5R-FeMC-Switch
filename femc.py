"""Чтение архивов CPK и доступ к исходным файлам, из которых собирается мод."""
import re
import struct
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image

COLUMN_TYPES = "BbHhIiQqfdIQ"
STRING = 10


class Table:
    """Таблица CriWare @UTF."""

    def __init__(self, data):
        if data[:4] != b"@UTF":
            raise ValueError("повреждённая таблица @UTF")
        self.data = data
        rows, strings, _, _, columns, self.width, self.count = struct.unpack_from(">4IHHI", data, 8)
        self.rows, self.strings = rows + 8, strings + 8
        self.columns = {}
        pos, offset = 32, 0
        for _ in range(columns):
            flags, name = struct.unpack_from(">BI", data, pos)
            pos += 5
            kind, mode = flags & 15, flags >> 4
            fmt = ">" + COLUMN_TYPES[kind]
            if mode == 5:
                self.columns[self.string(name)] = fmt, kind, True, offset
                offset += struct.calcsize(fmt)
            elif mode == 3:
                self.columns[self.string(name)] = fmt, kind, False, pos
                pos += struct.calcsize(fmt)

    def string(self, offset):
        start = self.strings + offset
        return self.data[start : self.data.index(0, start)].decode()

    def row(self, index):
        result = {}
        for name, (fmt, kind, per_row, offset) in self.columns.items():
            base = self.rows + self.width * index if per_row else 0
            value = struct.unpack_from(fmt, self.data, base + offset)[0]
            result[name] = self.string(value) if kind == STRING else value
        return result


class Cpk:
    """Архив CPK. Файл может быть разбит на части 00, 01, 02... внутри папки."""

    def __init__(self, path):
        path = Path(path)
        parts = sorted(path.iterdir()) if path.is_dir() else [path]
        self.parts, self.size = [], 0
        for part in parts:
            self.parts.append((self.size, part))
            self.size += part.stat().st_size
        header = self.table(0).row(0)
        base = min(header["TocOffset"], header["ContentOffset"])
        toc = self.table(header["TocOffset"])
        self.files = {}
        for i in range(toc.count):
            row = toc.row(i)
            key = f"{row['DirName']}/{row['FileName']}"
            self.files[key] = base + row["FileOffset"], row["FileSize"]

    def read(self, offset, size):
        result = bytearray()
        for start, part in self.parts:
            end = start + part.stat().st_size
            if offset + size <= start or end <= offset:
                continue
            first = max(offset, start)
            with part.open("rb") as file:
                file.seek(first - start)
                result += file.read(min(offset + size, end) - first)
        if len(result) != size:
            raise ValueError(f"{self.parts[0][1]}: файл обрезан")
        return bytes(result)

    def table(self, offset):
        size = struct.unpack("<Q", self.read(offset + 8, 8))[0]
        return Table(self.read(offset + 16, size))

    def extract(self, key):
        return unpack(self.read(*self.files[key]))


def unpack(data):
    """Распаковывает CRILAYLA, остальные данные возвращает без изменений."""
    if not data.startswith(b"CRILAYLA"):
        return data
    size, compressed = struct.unpack_from("<II", data, 8)
    header = 16 + compressed
    out = bytearray(data[header : header + 256]) + bytearray(size)
    pos, buffer, available = header, 0, 0

    def bits(count):
        nonlocal pos, buffer, available
        while available < count:
            pos -= 1
            buffer = buffer << 8 | data[pos]
            available += 8
        available -= count
        value = buffer >> available
        buffer &= (1 << available) - 1
        return value

    write = len(out)
    while write > 256:
        if not bits(1):
            write -= 1
            out[write] = bits(8)
            continue
        distance, length = bits(13) + 3, 3
        for width in (2, 3, 5, 8):
            step = bits(width)
            length += step
            if step != (1 << width) - 1:
                break
        else:
            while step == 255:
                step = bits(8)
                length += step
        for _ in range(length):
            write -= 1
            out[write] = out[write + distance]
    return bytes(out)


def textures(data):
    """Находит внутри файла все текстуры DDS."""
    for match in re.finditer(rb"DDS \x7c\0\0\0", data):
        start = match.start()
        height, width = struct.unpack_from("<II", data, start + 12)
        levels = max(1, struct.unpack_from("<I", data, start + 28)[0])
        codec = data[start + 84 : start + 88]
        block = 8 if codec == b"DXT1" else 16
        end = start + (148 if codec == b"DX10" else 128)
        for level in range(levels):
            across, down = ((max(1, side >> level) + 3) // 4 for side in (width, height))
            end += across * down * block
        yield data[start:end]


def encode(image, codec):
    buffer = BytesIO()
    image.save(buffer, "DDS", pixel_format=codec)
    data = bytearray(buffer.getvalue())
    struct.pack_into("<I", data, 20, len(data) - 128)
    return data


@lru_cache(1024)
def resize_texture(texture, mode):
    """Уменьшает текстуру, чтобы она помещалась в память Switch.

    model: модели, сторона не больше 512, со всеми мип-уровнями
    half: портреты и вставки, вдвое, фильтр Ланцоша
    box: спрайты интерфейса, вдвое, усреднение
    encode: тот же размер, но в формате DXT
    """
    try:
        image = Image.open(BytesIO(texture))
    except NotImplementedError:
        return texture
    codec = texture[84:88].decode("latin1")
    width, height = image.size
    if mode == "encode":
        return bytes(encode(image.convert("RGBA"), codec if codec == "DXT3" else "DXT5"))
    if mode == "half":
        size = max(1, width // 2), max(1, height // 2)
        return bytes(encode(image.convert("RGBA").resize(size, Image.Resampling.LANCZOS), "DXT5"))
    if mode == "box":
        size = max(1, width // 2), max(1, height // 2)
        small = image.convert("RGBA").resize(size, Image.Resampling.BOX)
        canvas = Image.new("RGBA", [(side + 3) // 4 * 4 for side in size])
        canvas.paste(small)
        return bytes(encode(canvas, codec if codec == "DXT3" else "DXT5"))

    if max(width, height) <= 256 and codec != "DX10":
        return texture
    image = image.convert("RGBA")
    if codec == "DX10" or (codec == "DXT1" and image.getchannel("A").getextrema()[0] < 255):
        codec = "DXT5"
    if codec == "DXT1":
        image = image.convert("RGB")
    while max(width, height) > 512:
        width, height = width // 2, height // 2
    if max(width, height) == 512 and min(width, height) >= 256:
        width, height = width // 2, height // 2
    levels = max(1, struct.unpack_from("<I", texture, 28)[0])
    result = bytearray()
    for level in range(levels):
        size = max(1, width >> level), max(1, height >> level)
        data = encode(image.resize(size, Image.Resampling.LANCZOS), codec)
        result += data[128:] if level else data
    if levels > 1:
        flags = struct.unpack_from("<I", result, 8)[0]
        struct.pack_into("<I", result, 8, flags | 0x20000)
        struct.pack_into("<I", result, 28, levels)
        struct.pack_into("<I", result, 108, 0x401008)
    return bytes(result)


def unpack_glz(data):
    size, marker = struct.unpack_from("<I", data, 8)[0], data[16]
    out, pos = bytearray(), 32
    while len(out) < size:
        value = data[pos]
        pos += 1
        if value != marker:
            out.append(value)
            continue
        distance = data[pos]
        pos += 1
        if distance == marker:
            out.append(marker)
            continue
        length = data[pos]
        pos += 1
        distance -= distance > marker
        chunk = bytes(out[-distance:])
        out += (chunk * (length // distance + 1))[:length]
    return bytes(out)


def pack_glz(data, header):
    marker = min(range(256), key=lambda value: data.count(bytes([value])))
    out, pos = bytearray(), 0
    while pos < len(data):
        best = best_distance = 0
        for distance in (16, 8, 32, 4, 48, 64, 1, 2, 12, 24, 128):
            if distance > pos:
                continue
            length, limit = 0, min(255, len(data) - pos)
            while length < limit and data[pos + length] == data[pos + length - distance]:
                length += 1
            if length > best:
                best, best_distance = length, distance
            if length > 100:
                break
        if best >= 4:
            out += bytes([marker, best_distance + (best_distance >= marker), best])
            pos += best
        else:
            out += data[pos : pos + 1] * (1 + (data[pos] == marker))
            pos += 1
    result = bytearray(header)
    struct.pack_into("<II", result, 8, len(data), len(out) + 32)
    result[16] = marker
    return bytes(result + out)


@lru_cache(64)
def resize_cutin(frame):
    """Кадр боевой вставки: текстура DDS, сжатая GLZ."""
    return pack_glz(resize_texture(unpack_glz(frame), "half"), frame[:32])


def cutins(data):
    """Находит кадры боевых вставок."""
    pos = 4
    for _ in range(struct.unpack_from(">I", data)[0]):
        size = struct.unpack_from(">I", data, pos + 4)[0]
        yield data[pos + 40 : pos + 8 + size]
        pos += 8 + size


class Sources:
    """Исходные файлы по именам вида «game:путь» или «femc:путь».

    Приставка (например, «half:femc:путь») даёт обработанные текстуры из этого файла.
    """

    def __init__(self, femc, voice, mognet, game):
        self.folders = {"femc": Path(femc), "voice": Path(voice)}
        self.mognet = Cpk(mognet)
        self.game = {}
        for path in sorted(Path(game).rglob("*.CPK")):
            cpk = Cpk(path)
            self.game.update(dict.fromkeys(cpk.files, cpk))

    @lru_cache(96)
    def read(self, name):
        kind, _, path = name.partition(":")
        if kind == "cutin":
            return b"".join(map(resize_cutin, cutins(self.read(path))))
        if kind in ("model", "half", "box", "encode"):
            return b"".join(resize_texture(texture, kind) for texture in textures(self.read(path)))
        if kind == "mognet":
            return self.mognet.extract(path) if path else self.mognet.read(0, self.mognet.size)
        if kind == "game":
            return self.game[path].extract(path)
        return (self.folders[kind] / path).read_bytes()
