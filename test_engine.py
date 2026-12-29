import os
import struct
import tempfile
import unittest
from pathlib import Path

from engine import GTA, ZERO, Cancelled, convert

TOOL = os.environ.get("ISO2GOD", str(Path(__file__).resolve().with_name("iso2god")))


def fixture(path, tid=GTA, install=False, number=1, base=0):
    # Synthetic directory tree and execution metadata. No executable code.
    data = bytearray(256 * 2048)
    magic = b"MICROSOFT*XBOX*MEDIA"
    struct.pack_into("<20sII", data, 65536, magic, 40, 2048)
    data[33 * 2048 - 20 : 33 * 2048] = magic

    def entry(sec, name, target, folder=False, index=0, more=False):
        struct.pack_into(
            "<HHIIBB",
            data,
            sec * 2048 + index * 64,
            0,
            16 * (index + 1) if more else 0,
            target,
            2048,
            16 if folder else 32,
            len(name),
        )
        start = sec * 2048 + index * 64 + 14
        data[start : start + len(name)] = name.encode()

    if install:
        for i, name in enumerate(["content", ZERO, tid, "00000002"]):
            entry(40 + i, name, 41 + i, True)
        for i in range(4):
            entry(44, "PACK" + str(i), 50 + i, False, i, i < 3)
            data[(50 + i) * 2048] = i + 1
    else:
        entry(40, "default.xex", 50)
        struct.pack_into(
            ">4s7I", data, 50 * 2048, b"XEX2", 1, 512, 0, 128, 1, 0x40006, 32
        )
        struct.pack_into(
            ">IIII4BI",
            data,
            50 * 2048 + 32,
            123 + number,
            1,
            1,
            int(tid, 16),
            0,
            0,
            number,
            2,
            0,
        )
    with path.open("wb") as f:
        f.seek(base)
        f.write(data)
    return path


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name).resolve()
        self.a = fixture(self.out / "Диск 1.iso", install=True, base=0x2080000)
        self.b = fixture(self.out / "Play.iso")

    def make(self, mode, *items, **kwargs):
        return convert(TOOL, mode, items, self.out, lambda s: None, **kwargs)

    def test_auto(self):
        result = self.make("auto", self.b, self.a) / GTA
        self.assertEqual((result / "00000002" / "PACK3").read_bytes()[0], 4)
        self.assertTrue(list(result.glob("00007000/*.data/Data0000")))

    def test_single(self):
        d = fixture(self.b, "12345678")
        result = self.make("single", d, trim=False)
        self.assertTrue(list(result.rglob("Data0000")))
        with self.assertRaisesRegex(ValueError, "уже существует"):
            self.make("single", d)

    def test_two(self):
        result = self.make(
            "both", fixture(self.a, "12345678"), fixture(self.b, "12345678", number=2)
        )
        self.assertEqual(len(list(result.rglob("Data0000"))), 2)

    def test_wrong(self):
        with self.assertRaisesRegex(ValueError, "разный Title"):
            self.make("both", fixture(self.a, "12345678"), self.b)

    def test_cancel(self):
        with self.assertRaises(Cancelled):
            self.make("auto", self.a, self.b, cancelled=lambda: True)

    def test_corrupt(self):
        self.b.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "раздел"):
            self.make("single", self.b)

    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError, "одинаковых"):
            self.make("both", self.b, self.b)

    def test_manual(self):
        self.make("install", self.a, self.b)

    def test_mismatch(self):
        with self.assertRaisesRegex(ValueError, "не соответствуют"):
            self.make("auto", self.a, fixture(self.b, "12345678"))
        self.assertFalse(list(self.out.glob(".discport-*")))

    def test_title(self):
        result = self.make("auto", self.a, self.b)
        self.assertEqual(result.name, "GTA V")
        self.assertEqual(list(result.iterdir()), [result / GTA])

    def source(self):
        folder = self.out / "Герои III"
        folder.mkdir()
        (folder / "default.xex").write_bytes(
            fixture(self.b, "12345678").read_bytes()[50 * 2048 : 51 * 2048]
        )
        return folder

    def test_folder(self):
        from engine import Disc, read_at
        from xdvdfs import pack

        folder = self.source()
        (folder / ".DS_Store").touch()
        maps = folder / "Maps"
        maps.mkdir()
        for i in range(150):
            (maps / f"map{i}").write_bytes(bytes([i]) * 2051)
        image = self.out / "x.iso"
        pack(folder, image, lambda msg: None, lambda: None)
        disc = Disc(image)
        self.assertEqual(set(disc.root), {"MAPS", "DEFAULT.XEX"})
        with image.open("rb") as f:
            entries = disc.directory(f, disc.root["MAPS"])
            for i in range(150):
                start, size, _ = entries[f"MAP{i}"]
                self.assertEqual(read_at(f, start * 2048, size), bytes([i]) * 2051)
        dest = self.out / "result"
        dest.mkdir()
        result = convert(TOOL, "folder", [folder], dest, lambda msg: None)
        self.assertEqual(result.name, folder.name)
        self.assertTrue(list(result.glob("12345678/00007000/*.data/Data0000")))
        self.assertEqual(list(dest.iterdir()), [result])

    def test_folder_errors(self):
        folder = self.source()
        with self.assertRaisesRegex(ValueError, "пределами"):
            convert(TOOL, "folder", [folder], folder)
        with self.assertRaisesRegex(ValueError, "уже существует"):
            self.make("folder", folder)
        (folder / "default.xex").unlink()
        with self.assertRaisesRegex(ValueError, "default.xex"):
            self.make("folder", folder)
        self.assertFalse(list(self.out.glob(".discport-*")))

    def test_cancel_folder(self):
        folder = self.source()
        messages = []
        with self.assertRaises(Cancelled):
            convert(
                TOOL,
                "folder",
                [folder],
                self.out,
                messages.append,
                lambda: any("Собираю" in m for m in messages),
            )
        self.assertFalse(list(self.out.glob(".discport-*")))
        self.assertTrue((folder / "default.xex").exists())

    def test_custom(self):
        result = self.make("single", fixture(self.b, "12345678"), name="../Игра: тест")
        self.assertEqual(result.parent, self.out)
        self.assertEqual(result.name, "-Игра- тест")

    def test_heroes_name(self):
        import subprocess

        from engine import rename_god

        d = fixture(self.b, "48334D33")
        legacy = self.out / "legacy"
        legacy.mkdir()
        subprocess.run(
            [TOOL, "--trim=none", str(d), str(legacy)], check=True, capture_output=True
        )

        def header(root):
            return next(p for p in root.glob("48334D33/00007000/*") if p.is_file())

        old = header(legacy)
        before = old.read_bytes()
        new = rename_god(old, "Герои III")
        fresh = header(self.make("single", d, name="Герои III", trim=False))
        self.assertEqual(before, old.read_bytes())
        self.assertEqual(new.name, old.name)
        self.assertEqual(new.read_bytes(), fresh.read_bytes())
        for offset in (0x411, 0x1691):
            self.assertEqual(
                new.read_bytes()[offset : offset + 18].decode("utf-16-be"), "Герои III"
            )
        self.assertEqual(
            rename_god(new, "A").read_bytes(),
            header(self.make("single", d, name="A", trim=False)).read_bytes(),
        )

    def test_bad_header(self):
        from engine import rename_god

        for value in ("", "0" * 8, "a" * 64, "Name"):
            with self.assertRaises(ValueError):
                rename_god(self.b, value)
        self.assertFalse(list(self.out.glob("DiscPort-Title-*")))
