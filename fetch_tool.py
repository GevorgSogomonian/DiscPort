"""Install only the pinned upstream binary matching this computer."""

import hashlib
import platform
from pathlib import Path
from urllib.request import urlopen

DIGESTS = {
    "aarch64-macos": "fac0e506a668a1616270082caf18ddd7e7cfda96aac23a20d8161e65bf3d911b",
    "x86_64-macos": "a06eb89ed0915bacc230cf6069e81e4116879fb2ccd7ab2b692fef6c1b34095c",
    "x86_64-linux": "4cee1da8dff34659246a4e26bfafd56d023b1ff6b07b3f652b9302b1d2b089a1",
}

if __name__ == "__main__":
    arch = platform.machine().replace("arm64", "aarch64")
    key = (
        arch
        + "-"
        + ("macos" if platform.system() == "Darwin" else platform.system().lower())
    )
    if key not in DIGESTS:
        raise SystemExit("Нет сборки iso2god для " + key)
    path = Path(__file__).resolve().with_name("iso2god")

    def ok(data):
        return hashlib.sha256(data).hexdigest() == DIGESTS[key]

    if path.is_symlink():
        raise SystemExit("Недопустимая ссылка iso2god")
    if not path.exists() or not ok(path.read_bytes()):
        address = (
            "https://github.com/iliazeus/iso2god-rs/releases/download/v1.8.1/iso2god-"
            + key
        )
        with urlopen(address, timeout=90) as response:
            binary = response.read(5_000_000)
        if not ok(binary):
            raise SystemExit(
                "Контрольная сумма iso2god не совпала. Сборка остановлена."
            )
        path.write_bytes(binary)
    path.chmod(0o755)
