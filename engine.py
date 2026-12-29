"""Local Xbox 360 disc preparation. Only copy validated content paths."""

import hashlib
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
from pathlib import Path

from xdvdfs import pack

ZERO = "0" * 16
GTA = "545408A7"
SECTOR = 2048


def game_title(value):
    # The shorter of the two UTF-16BE title fields has 64 code units.
    value = value.strip()
    if not value or re.fullmatch("0+", value) or any(ord(c) < 32 for c in value):
        raise ValueError("Укажите название игры для Xbox.")
    if len(value.encode("utf-16-be")) > 126:
        raise ValueError("Сократите название игры до 63 символов.")
    return value


def rename_god(source, name):
    """Export a new header only, matching iso2god-rs 1.8.1 --game-title."""
    encoded = game_title(name).encode("utf-16-be")
    source = Path(source)
    with source.open("rb") as stream:
        data = bytearray(stream.read(0xB001))
    if (
        len(data) != 0xB000
        or data[:4] != b"LIVE"
        or any(data[4:0x104])
        or data[0x340:0x34C] != bytes.fromhex("0000ad0e0000700000000002")
        or data[0x32C:0x340] != hashlib.sha1(data[0x344:]).digest()
    ):
        raise ValueError(
            "Выберите целый файл заголовка GOD из DiscPort рядом с папкой .data."
        )
    for start, width in ((0x411, 256), (0x1691, 128)):
        data[start : start + width] = encoded.ljust(width, b"\x00")
    data[0x32C:0x340] = hashlib.sha1(data[0x344:]).digest()
    folder = Path(tempfile.mkdtemp(prefix="DiscPort-Title-", dir=source.parent))
    target = folder / source.name
    with target.open("xb") as f:
        f.write(data)
    return target


class Cancelled(Exception):
    pass


def read_at(stream, offset, length):
    stream.seek(offset)
    data = stream.read(length)
    if len(data) != length:
        raise ValueError(f"Неполный ISO. Чтение прервалось на позиции {offset}.")
    return data


class Disc:
    def __init__(self, path):
        self.path = Path(path).resolve(strict=True)
        self.size = self.path.stat().st_size
        with self.path.open("rb") as f:
            for base in (0, 0x2080000, 0xFD90000, 0x18300000):
                f.seek(base + 32 * SECTOR)
                if f.read(20) == b"MICROSOFT*XBOX*MEDIA":
                    self.base = base
                    root = struct.unpack("<II", f.read(8))
                    break
            else:
                raise ValueError(
                    f"{self.path.name} — раздел Xbox не найден. Проверьте ISO."
                )
            self.root = self.directory(f, root)
            self.packs = {}
            node = self.root.get("CONTENT")
            if node and node[2]:
                node = self.directory(f, node).get(ZERO)
                if node and node[2]:
                    for tid, folder in self.directory(f, node).items():
                        if folder[2] and re.fullmatch("[A-F0-9]{8}", tid):
                            pack = self.directory(f, folder).get("00000002")
                            if pack and pack[2]:
                                entries = self.directory(f, pack)
                                if entries:
                                    self.packs[tid] = entries

    def directory(self, f, node):
        sector, length = node[:2]
        if not 0 < length <= 4 * 1024**2:
            raise ValueError("Некорректный размер каталога ISO.")
        table = read_at(f, self.base + sector * SECTOR, length)
        todo, seen, found = [0], set(), {}
        while todo:
            pos = todo.pop()
            if pos in seen or pos + 14 > length:
                raise ValueError("Повреждено дерево каталога ISO.")
            seen.add(pos)
            left, right, start, size, flags, n = struct.unpack_from(
                "<HHIIBB", table, pos
            )
            if start == 0xFFFFFFFF:
                continue
            if pos + 14 + n > length or self.base + start * SECTOR + size > self.size:
                raise ValueError(
                    "Файл выходит за границы ISO. Проверьте целостность образа."
                )
            name = table[pos + 14 : pos + 14 + n].decode("latin1").upper()
            if name in found:
                raise ValueError("Повторяющееся имя в ISO.")
            found[name] = (start, size, bool(flags & 16))
            todo.extend(x * 4 for x in (left, right) if x)
        return found

    def extract(self, tid, dest, report, check):
        files = self.packs.get(tid, {})
        if not files or len(self.packs) != 1 or (tid == GTA and len(files) != 4):
            raise ValueError(
                "Установочные данные не соответствуют игровому диску или неполны."
            )
        dest.mkdir(parents=True)
        total = sum(v[1] for v in files.values())
        done = 0
        with self.path.open("rb") as f:
            for name, (start, size, folder) in files.items():
                if (
                    folder
                    or not size
                    or not re.fullmatch("[A-Z0-9_-][A-Z0-9_.-]{0,41}", name)
                ):
                    raise ValueError(
                        "Неподдерживаемое имя или структура установочного пакета."
                    )
                f.seek(self.base + start * SECTOR)
                with (dest / name).open("xb") as target:
                    while size:
                        check()
                        buf = f.read(min(size, 4 * 1024**2))
                        if not buf:
                            raise ValueError("Не удалось дочитать установочный диск.")
                        target.write(buf)
                        size -= len(buf)
                        done += len(buf)
                        report(f"Установочные данные · {done * 100 // total}%")


def convert(
    tool,
    mode,
    paths,
    output,
    report=print,
    cancelled=lambda: False,
    trim=True,
    name="",
    *,
    fallback="",
):
    def check():
        if cancelled():
            raise Cancelled()

    check()
    out = Path(output).resolve(strict=True)
    if mode == "folder":
        if len(paths) != 1:
            raise ValueError("Выберите одну папку игры.")
        source = Path(paths[0]).resolve(strict=True)
        if source == out or source in out.parents:
            raise ValueError(
                "Выберите папку для результата за пределами исходной игры."
            )
        with tempfile.TemporaryDirectory(prefix=".discport-xex-", dir=out) as tmp:
            image = Path(tmp) / "game.iso"
            pack(source, image, report, check)
            return convert(
                tool,
                "single",
                [image],
                out,
                report,
                cancelled,
                False,
                name,
                fallback=source.name,
            )
    if mode not in ("single", "auto", "install", "reverse", "both"):
        raise ValueError("Неизвестный режим.")
    if len(paths) != (1 if mode == "single" else 2):
        raise ValueError("Проверьте число дисков.")
    check()
    report("Читаю каталоги дисков…")
    discs = [Disc(p) for p in paths]
    if len(discs) == 2 and discs[0].path.samefile(discs[1].path):
        raise ValueError("Выбраны два одинаковых файла.")
    setup = None
    if mode == "auto":
        matches = [d for d in discs if d.packs]
        if len(matches) != 1:
            raise ValueError(
                "Не удалось однозначно определить установочный диск. Укажите роли вручную."
            )
        setup = matches[0]
    elif mode in ("install", "reverse"):
        setup = discs[int(mode == "reverse")]
    games = [d for d in discs if d != setup]
    if setup and not setup.packs:
        raise ValueError(
            "На выбранном диске нет установочных пакетов 00000002. Проверьте роли дисков."
        )
    if any(GTA in d.packs for d in games):
        raise ValueError(
            "Обнаружен установочный диск GTA V. Выберите два диска и автоопределение."
        )
    if any("DEFAULT.XEX" not in d.root for d in games):
        raise ValueError("На игровом диске не найден default.xex.")
    need = sum(d.size for d in discs) * 1.03 + 16 * 1024**2
    if shutil.disk_usage(out).free < need:
        raise ValueError(f"Для работы оставьте {need / 1e9:.1f} ГБ свободного места.")
    with tempfile.TemporaryDirectory(prefix=".discport-", dir=out) as tmp:
        work = Path(tmp)

        def run(d, target, dry, display=""):
            check()
            args = [
                str(tool),
                "--dry-run" if dry else ("--trim=from-end" if trim else "--trim=none"),
                *([f"--game-title={display}"] if display else []),
                str(d.path),
                str(target),
            ]
            with tempfile.TemporaryFile() as log:
                with subprocess.Popen(
                    args, stdout=log, stderr=subprocess.STDOUT
                ) as proc:
                    try:
                        while proc.poll() is None:
                            check()
                            time.sleep(0.15)
                    finally:
                        if proc.poll() is None:
                            proc.kill()
                check()
                log.seek(0)
                text = log.read().decode(errors="replace")
                if proc.returncode:
                    raise ValueError(f"Ошибка iso2god · {d.path.name}\n{text[-550:]}")
                return text

        ids = []
        detected = ""
        for d in games:
            info = run(d, work, True)
            match = re.search(r"Title ID:\s*([0-9A-Fa-f]{8})", info)
            if not match:
                raise ValueError("Не удалось получить Title ID.")
            title_match = re.search(r"(?m)^[ \t]*Name:[ \t]*(.+)$", info)
            if title_match and title_match[1].strip().lower() not in (
                "unknown",
                "00000000",
                "(unknown)",
            ):
                detected = detected or title_match[1].strip()
            ids.append(match[1].upper())
        tid = ids[0]
        if len(set(ids)) != 1:
            raise ValueError("У дисков разный Title ID. Проверьте выбранную пару.")
        if tid == GTA and not setup:
            raise ValueError(
                "Для GTA V добавьте установочный диск в режиме двух дисков."
            )
        raw = name.strip() or detected or fallback or games[0].path.stem
        if not name.strip() and re.fullmatch("0+", raw.strip()):
            raw = "Герои III" if tid == "48334D33" else f"Xbox 360 - {tid}"
        display = (
            game_title(name)
            if name.strip()
            else game_title(
                raw.encode("utf-16-be")[:126].decode("utf-16-be", errors="ignore")
            )
        )
        safe = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", raw).strip(" .")
        safe = safe.encode()[:220].decode(errors="ignore").rstrip(" .")
        final = out / (safe or tid)
        if os.path.lexists(final):
            raise ValueError(f"{final.name} уже существует. Выберите другую папку.")
        root = work / "export"
        title = root / tid
        god = title / "00007000"
        god.mkdir(parents=True)
        if setup:
            setup.extract(tid, title / "00000002", report, check)
        for i, d in enumerate(games):
            report(f"Создаю GOD · диск {discs.index(d) + 1} · {tid}")
            dest = work / str(i)
            dest.mkdir()
            run(d, dest, False, display)
            folders = list(dest.rglob("00007000"))
            if len(folders) != 1 or folders[0].parent.name.upper() != tid:
                raise ValueError("Не удалось проверить структуру GOD.")
            folder = folders[0]
            headers = [
                p
                for p in folder.iterdir()
                if p.is_file() and not p.name.startswith(".")
            ]
            if len(headers) != 1 or not headers[0].stat().st_size:
                raise ValueError("Отсутствует заголовок GOD.")
            header = headers[0]
            data = folder / (header.name + ".data")
            if (
                not (data / "Data0000").is_file()
                or not (data / "Data0000").stat().st_size
            ):
                raise ValueError("Отсутствует первый блок GOD.")
            for source in (header, data):
                if (god / source.name).exists():
                    raise ValueError(
                        "Имена пакетов совпали. Совместное сохранение небезопасно."
                    )
                source.rename(god / source.name)
        check()
        if os.path.lexists(final):
            raise ValueError("Папка результата уже существует.")
        root.rename(final)
        return final
