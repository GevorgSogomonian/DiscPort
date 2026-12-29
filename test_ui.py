import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import tempfile
import time
from pathlib import Path

from discport import STYLE, QApplication, QSettings, Window
from test_engine import fixture

with tempfile.TemporaryDirectory() as tmp:
    app = QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, tmp)
    w = Window()
    w.show()
    w.two.click()
    app.processEvents()
    assert w.b.isVisible()
    w.out.put(tmp)
    w.a.put(fixture(Path(tmp) / "Play.iso"))
    w.b.put(fixture(Path(tmp) / "Установка.iso", install=True))
    assert w.start.isEnabled()
    w.start.click()
    start = time.monotonic()
    while w.job and time.monotonic() - start < 30:
        app.processEvents()
        time.sleep(0.02)
    assert w.result and w.open.isVisible(), w.status.text()
    assert len(list(w.result.rglob("Data0000"))) == 1
    w.one.click()
    assert not w.b.isVisible()
    w.folder.click()
    assert w.src.isVisible() and not w.a.isVisible() and not w.start.isEnabled()
    src = Path(tmp) / "source"
    src.mkdir()
    (src / "default.xex").write_bytes(
        fixture(Path(tmp) / "Test.iso", "12345678").read_bytes()[50 * 2048 : 51 * 2048]
    )
    w.src.put(src)
    w.name.setText("Heroes III")
    w.start.click()
    start = time.monotonic()
    while w.job and time.monotonic() - start < 30:
        app.processEvents()
        time.sleep(0.02)
    assert w.result == Path(tmp).resolve() / "Heroes III", w.status.text()
    assert (w.result / "12345678" / "00007000").is_dir()
    from unittest.mock import patch

    header = next(
        p for p in (w.result / "12345678" / "00007000").iterdir() if p.is_file()
    )
    with (
        patch("discport.QFileDialog.getOpenFileName", return_value=(str(header), "")),
        patch("discport.QInputDialog.getText", return_value=("Герои III", True)),
        patch("discport.QDesktopServices.openUrl"),
        patch("discport.QMessageBox.information") as success,
    ):
        w.rename_button.click()
        success.assert_called_once()
    copy = next(header.parent.glob("DiscPort-Title-*/" + header.name))
    assert copy.read_bytes()[0x411:0x423].decode("utf-16-be") == "Герои III"
    w.close()
    print("UI OK")
