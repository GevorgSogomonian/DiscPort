"""Pack a local game directory as a temporary standalone XDVDFS image."""

import shutil
import struct
from pathlib import Path

SECTOR = 2048
MAGIC = b"MICROSOFT*XBOX*MEDIA"


def align(n, block=SECTOR):
    return (n + block - 1) // block * block


def pack(source, image, report, check):
    source = Path(source).resolve(strict=True)
    if not source.is_dir() or source in image.resolve().parents:
        raise ValueError("Выберите папку для результата за пределами исходной игры.")
    if not any(
        p.name.upper() == "DEFAULT.XEX" and p.is_file() for p in source.iterdir()
    ):
        raise ValueError("Выберите папку, в которой лежит default.xex.")
    report("Проверяю файлы игры…")
    cursor = 34 * SECTOR
    blocks = []

    def allocate(item, size):
        nonlocal cursor
        start = cursor // SECTOR
        blocks.append((cursor, item, size))
        cursor += align(size)
        return start, size

    def scan(folder):
        # Directory links are 16-bit offsets in four-byte units.
        entries = {}
        for path in folder.iterdir():
            check()
            if path.name == ".DS_Store" or path.name.startswith("._"):
                continue
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise ValueError(f"Недопустимый файл или ссылка: {path.name}")
            try:
                name = path.name.encode("cp1252")
            except UnicodeEncodeError:
                raise ValueError(f"Имя не поддерживается XDVDFS: {path.name}") from None
            if len(name) > 255 or b"\\" in name or name.upper() in entries:
                raise ValueError(f"Некорректное или повторяющееся имя: {path.name}")
            entries[name.upper()] = (name, path)
        items = [entries[k] for k in sorted(entries)]
        table = bytearray()

        def tree(lo, hi):
            if lo >= hi:
                return 0
            mid = (lo + hi) // 2
            name, path = items[mid]
            length = align(14 + len(name), 4)
            if len(table) % SECTOR + length > SECTOR:
                table.extend(b"\xff" * (align(len(table)) - len(table)))
            pos = len(table)
            if pos // 4 >= 65535:
                raise ValueError(f"Слишком много записей в каталоге {folder.name}.")
            table.extend(b"\xff" * length)
            directory = path.is_dir()
            if directory:
                start, size = scan(path)
            else:
                size = path.stat().st_size
                if size > 0xFFFFFFFF:
                    raise ValueError(f"Файл слишком большой для XDVDFS: {path.name}")
                start, size = allocate(path, size)
            left = tree(lo, mid)
            right = tree(mid + 1, hi)
            struct.pack_into(
                "<HHIIBB",
                table,
                pos,
                left,
                right,
                start,
                size,
                16 if directory else 32,
                len(name),
            )
            table[pos + 14 : pos + 14 + len(name)] = name
            return pos // 4

        tree(0, len(items))
        table.extend(b"\xff" * (align(len(table) or 1) - len(table)))
        return allocate(table, len(table))

    root = scan(source)
    total = align(cursor, 32 * SECTOR)
    need = total * 2.06 + 16 * 1024**2
    if shutil.disk_usage(image.parent).free < need:
        raise ValueError(
            f"Для образа и GOD нужно {need / 1e9:.1f} ГБ свободного места."
        )
    with image.open("xb") as out:
        out.seek(32 * SECTOR)
        out.write(struct.pack("<20sII", MAGIC, *root))
        out.seek(33 * SECTOR - len(MAGIC))
        out.write(MAGIC)
        percent = -1
        for offset, item, remaining in blocks:
            check()
            out.seek(offset)
            if isinstance(item, bytearray):
                out.write(item)
                continue
            with item.open("rb") as src:
                while remaining:
                    check()
                    chunk = src.read(min(remaining, 4 * 1024**2))
                    if not chunk:
                        raise ValueError(
                            f"Файл изменился во время упаковки: {item.name}"
                        )
                    out.write(chunk)
                    remaining -= len(chunk)
                    current = out.tell() * 100 // total
                    if current != percent:
                        percent = current
                        report(f"Собираю образ · {percent}%")
                if src.read(1):
                    raise ValueError(f"Файл изменился во время упаковки: {item.name}")
        out.truncate(total)
