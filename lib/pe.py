"""Name and icon of a Windows program, from the resources in its file. The file is somebody else's: anything damaged gives nothing."""
import mmap, re, struct, zlib


def _resources(d):
    """(find, read): find(type) lists the entries of one resource type as {id: (offset, size)}"""
    pe, = struct.unpack_from("<I", d, 60)
    if d[pe:pe + 4] != b"PE\0\0":
        raise ValueError("no program")
    count, optional = struct.unpack_from("<H12xH", d, pe + 6)
    start = pe + 24
    magic, = struct.unpack_from("<H", d, start)
    root, = struct.unpack_from("<I", d, start + (112 if magic == 0x20b else 96) + 16)
    sections = [struct.unpack_from("<4I", d, start + optional + 40 * i + 8) for i in range(min(count, 96))]

    def offset(rva):
        for size, at, raw, pos in sections:
            if at <= rva < at + max(size, raw):
                return rva - at + pos
        raise ValueError("address outside the file")
    base = offset(root) if root else None

    def folder(at):
        named, ids = struct.unpack_from("<HH", d, base + at + 12)
        return [struct.unpack_from("<II", d, base + at + 16 + 8 * i) for i in range(min(named + ids, 4096))]

    def find(kind):
        found = {}
        for i, at in folder(0) if base is not None else ():
            if i == kind and at >> 31:
                for name, sub in folder(at & 0x7fffffff):
                    leaf = folder(sub & 0x7fffffff)[0][1] if sub >> 31 else sub
                    rva, size = struct.unpack_from("<II", d, base + leaf)
                    found[name] = offset(rva), size
        return found
    return find


def _png(w, h, rows):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"".join(b"\0" + r for r in rows))) + chunk(b"IEND", b""))


def _icon(data):
    """An icon image as PNG: newer ones are PNG already, the others are bitmaps, bottom row first"""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return data
    head, w, h, _, bits, packed = struct.unpack_from("<IiiHHI", data, 0)
    h //= 2         # the mask is below the picture
    colours, = struct.unpack_from("<I", data, 32)
    if packed or not (0 < w <= 512 and 0 < h <= 512) or bits not in (4, 8, 24, 32):
        return None
    palette = data[head:head + 4 * (colours or 1 << bits)] if bits <= 8 else b""
    start, line, mline = head + len(palette), (w * bits + 31) // 32 * 4, (w + 31) // 32 * 4
    mask = start + line * h
    if len(data) < mask:
        return None
    opaque = bits == 32 and any(data[start + 3:mask:4])     # else the mask says what is transparent
    rows = []
    for y in reversed(range(h)):
        row, out = data[start + line * y:start + line * (y + 1)], bytearray()
        holes = data[mask + mline * y:mask + mline * (y + 1)].ljust(mline, b"\0")
        for x in range(w):
            if bits <= 8:
                i = row[x] if bits == 8 else row[x // 2] >> (0 if x & 1 else 4) & 15
                b, g, r = palette[4 * i:4 * i + 3].ljust(3, b"\0")
            else:
                b, g, r = row[x * bits // 8:x * bits // 8 + 3]
            out += bytes((r, g, b, row[4 * x + 3] if opaque else 0 if holes[x // 8] >> (7 - x % 8) & 1 else 255))
        rows.append(bytes(out))
    return _png(w, h, rows)


def _strings(data):
    """Names in the version information: UTF-16 key, 0, padding to 4 bytes, value, 0"""
    found = {}
    for key in ("ProductName", "FileDescription"):
        at = data.find((key + "\0").encode("utf-16le"))
        if at >= 0:
            text = data[at + 2 * len(key) + 2:at + 700].decode("utf-16le", "replace").lstrip("\0").split("\0")[0]
            found[key] = " ".join(text.split())
    return found


def describe(file, stem):
    """(title, PNG or None) of an open program file called stem.exe. The title is the name in the file that has the name of the
    file in it (many programs have a sentence, or the name of a whole suite, in one of the two)."""
    title = icon = None
    try:
        with mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as d:
            find = _resources(d)
            word = re.match(r"[a-z]*", stem.lower())[0]
            for at, size in list(find(16).values())[:1]:
                names = [n for n in _strings(d[at:at + min(size, 1 << 16)]).values()
                         if len(word) > 1 and word in re.sub(r"[^a-z]", "", n.lower()) and len(n) <= 60]
                title = min(names, key=len, default=None)
            groups, images = find(14), find(3)
            for at, size in list(groups.values())[:1]:      # Windows shows the first one
                n = min(struct.unpack_from("<H", d, at + 4)[0], 64)
                sizes = [struct.unpack_from("<BBBxHHIH", d, at + 6 + 14 * i) for i in range(n)]
                for w, _, _, _, bits, length, ident in sorted(sizes, key=lambda s: (s[0] or 256, s[4]), reverse=True):
                    if ident in images and images[ident][1] <= 4 << 20:
                        pos, length = images[ident]
                        icon = _icon(d[pos:pos + length])
                        if icon:
                            break
    except (ValueError, struct.error, IndexError, OSError, RecursionError):
        pass
    return title, icon
