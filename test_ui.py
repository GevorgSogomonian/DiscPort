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
    w.close()
    print("UI OK")
