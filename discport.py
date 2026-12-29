import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from engine import Cancelled, convert, rename_god

TOOL = Path(__file__).resolve().with_name("iso2god")
GUIDE = """
<h2>Как подготовить игру</h2>
<p>Выбирайте локальные ISO Xbox 360 или папку с игрой. Если файл в iCloud, сначала скачайте его на Mac. Закончите копирование образа до запуска. Все операции выполняются локально.</p>
<h3>Один диск</h3>
<p>Выберите игровой ISO. DiscPort создаст пакет Games on Demand (GOD) в папке <b>00007000</b>. Опция удаления пустого места обрезает неиспользуемый хвост образа в результате. Исходный ISO остаётся целым.</p>
<h3>Два диска</h3>
<p><b>GTA V.</b> Выберите оба ISO в любом порядке и оставьте «Авто». Программа найдёт четыре файла установочного диска в <b>00000002</b> и преобразует игровой диск в GOD. Проверьте, что в папке <b>545408A7</b> появились обе подпапки.</p>
<p><b>Другие игры.</b> Авто ищет один диск с готовым набором Content/0000000000000000/TitleID/00000002. Если назначение известно, задайте его вручную. Для двух игровых дисков выберите «Оба игровые». Их Title ID должны совпадать, а пакеты должны иметь разные имена. Автоматическую смену дисков на консоли программа не настраивает.</p>
<p>Диски с особым установщиком, несколькими Title ID, отдельными архивами DLC и схемой FFFFFFFF могут требовать другого способа установки.</p>
<h3>Папка XEX → GOD</h3>
<p>Распакуйте архив целиком. Выберите папку, где лежат <b>default.xex</b> и файлы игры. Сохраняйте результат вне исходной папки. Для временного образа и GOD понадобится чуть больше двойного размера игры. Образ удалится автоматически. У самодельных портов запись в папку игры может не работать после упаковки. Сохраните исходники до проверки на консоли.</p>
<h3>Куда копировать</h3>
<p>Название для меню Xbox и папки можно указать вручную (до 63 символов). По умолчанию оно берётся из метаданных или имени исходника. Пример результата для GTA V — <b>GTA V → 545408A7 → 00007000 и 00000002</b>.</p>
<p>Откройте папку с названием игры. Перенесите папку с восьмизначным кодом игры на флешку. В XeXMenu нажмите RB до файлового менеджера, X → Usb0, выделите код игры, Y → Copy. На Hdd1 откройте Content → 0000000000000000 и нажмите Y → Paste. Не заменяйте целиком существующую библиотеку. Вернитесь в «Мои игры».</p>
<h3>Переименовать готовый GOD</h3>
<p>Скопируйте на Mac файл без расширения рядом с одноимённой папкой .data в 00007000. Нажмите «Переименовать GOD…», выберите этот файл и введите название. В новой папке откроется исправленная копия. Сохраните исходный файл и замените на консоли только заголовок с тем же именем. Папку .data оставьте на месте. Для двух игровых дисков повторите для каждого заголовка.</p>
<h3>Если что-то пошло не так</h3>
<p>Выбирайте пустую папку на внутреннем SSD со свободным местом чуть больше суммы размеров ISO. Если результат уже существует, выберите другое место. При ошибке чтения проверьте исходные файлы. Конвертация не исправляет повреждённые диски.</p>
<p>Используйте образы, которые вы вправе копировать. DiscPort использует iso2god-rs 1.8.1 (MIT) и PySide6 (LGPLv3). Образы и ключи в комплект не входят.</p>
"""
STYLE = """
QWidget { background:#11171e; color:#f1f5f8; font-size:14px; }
QFrame#card { background:#1b242e; border:1px solid #303b48; border-radius:14px; }
QLabel, QCheckBox { background:transparent; }
QLabel#muted { color:#abbcca; font-size:13px; }
QLabel#mark { color:#80e7bd; font-weight:700; font-size:12px; }
QLabel#title { font-weight:700; font-size:31px; }
QLabel#heading { font-weight:600; font-size:15px; }
QPushButton, QComboBox, QLineEdit { border:1px solid #394957; border-radius:9px; background:#24313c; padding:9px 16px; }
QPushButton:hover, QComboBox:hover {background:#334653;}
QPushButton:checked {background:#204739; color:#90f4c7; border-color:#4bc79b;font-weight:600;}
QPushButton#primary {background:#87efbf;color:#10271e;font-weight:700;border:0;padding:13px 22px;}
QPushButton#primary:hover {background:#b4ffda;}
QPushButton#primary:disabled, QPushButton:disabled {background:#26333d;color:#93a0ac;}
QProgressBar {background:#293847; border:0;border-radius:3px;max-height:6px;}
QProgressBar::chunk {background:#80e7bd; border-radius:3px;}
QTextBrowser {border:none; padding:8px;}
QToolTip {color:white;background:#2c3944;}
"""


def label(text, name=""):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(name)
    return w


def button(text, fn):
    b = QPushButton(text)
    b.clicked.connect(fn)
    b.setCursor(Qt.PointingHandCursor)
    return b


class PathRow(QFrame):
    changed = Signal()

    def __init__(self, caption, folder=False):
        super().__init__()
        self.folder = folder
        self.path = None
        self.setAcceptDrops(True)
        self.setObjectName("card")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(17, 12, 14, 12)
        col = QVBoxLayout()
        self.caption = label(caption, "heading")
        self.detail = label(
            "Папка на Mac или внешнем диске" if folder else "Перетащите ISO сюда",
            "muted",
        )
        col.addWidget(self.caption)
        col.addWidget(self.detail)
        layout.addLayout(col, 1)
        layout.addWidget(button("Выбрать…", self.pick))
        self.detail.setMinimumWidth(1)

    def put(self, path):
        if not path:
            return
        p = Path(path)
        if not (
            p.is_dir() if self.folder else p.is_file() and p.suffix.lower() == ".iso"
        ):
            return
        self.path = p
        self.detail.setToolTip(str(p))
        self.refresh()
        self.changed.emit()

    def refresh(self):
        if self.path:
            display = str(self.path) if self.folder else self.path.name
            self.detail.setText(
                self.detail.fontMetrics().elidedText(
                    display, Qt.ElideMiddle, max(260, self.width() - 180)
                )
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refresh()

    def pick(self):
        if self.folder:
            self.put(QFileDialog.getExistingDirectory(self, "Выберите папку"))
        else:
            self.put(
                QFileDialog.getOpenFileName(
                    self, "Выберите образ", "", "Xbox 360 (*.iso *.ISO)"
                )[0]
            )

    def accepts(self, event):
        urls = event.mimeData().urls()
        if len(urls) != 1 or not urls[0].isLocalFile():
            return False
        p = Path(urls[0].toLocalFile())
        return p.is_dir() if self.folder else p.suffix.lower() == ".iso" and p.is_file()

    def dragEnterEvent(self, event):
        if self.accepts(event):
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.accepts(event):
            self.put(event.mimeData().urls()[0].toLocalFile())
            event.acceptProposedAction()


class Job(QThread):
    message = Signal(str)

    def __init__(self, args):
        super().__init__()
        self.args = args
        self.stop = threading.Event()
        self.result = None
        self.error = ""

    def run(self):
        try:
            self.result = convert(
                TOOL,
                *self.args[:3],
                self.message.emit,
                self.stop.is_set,
                self.args[3],
                self.args[4],
            )
        except Cancelled:
            self.error = "Остановлено. Исходные файлы сохранены."
        except Exception as e:  # noqa: BLE001
            self.error = str(e)


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("DiscPort")
        self.resize(660, 565)
        self.setMinimumWidth(590)
        self.settings = QSettings("DiscPort", "DiscPort")
        self.job = None
        self.result = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        main = QVBoxLayout(self)
        main.setContentsMargins(30, 26, 30, 26)
        main.setSpacing(14)
        top = QHBoxLayout()
        brand = QVBoxLayout()
        brand.addWidget(label("XBOX 360    /    ISO / XEX → GOD", "mark"))
        brand.addWidget(label("DiscPort", "title"))
        top.addLayout(brand, 1)
        self.rename_button = button("Переименовать GOD…", self.rename_package)
        top.addWidget(self.rename_button)
        top.addWidget(button("Инструкция", self.guide))
        main.addLayout(top)
        self.form = QWidget()
        main.addWidget(self.form)
        form = QVBoxLayout(self.form)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(11)
        modes = QHBoxLayout()
        self.one = button("Один диск", lambda: self.mode(False))
        self.two = button("Два диска", lambda: self.mode(True))
        self.folder = button("Папка XEX → GOD", lambda: self.mode(False, True))
        for b in (self.one, self.two, self.folder):
            b.setCheckable(True)
            modes.addWidget(b)
        form.addLayout(modes)
        self.roles = QComboBox()
        self.roles.addItems(
            [
                "Авто  ·  Найти установочный диск (GTA V)",
                "Диск 1 — установка, диск 2 — игра",
                "Диск 1 — игра, диск 2 — установка",
                "Оба игровые  ·  Два пакета GOD",
            ]
        )
        self.roles.currentIndexChanged.connect(self.update_state)
        form.addWidget(self.roles)
        self.a = PathRow("Игровой диск")
        self.b = PathRow("Диск 2")
        self.out = PathRow("Куда сохранить", True)
        self.src = PathRow("Папка с default.xex", True)
        for row in (self.a, self.b, self.src, self.out):
            form.addWidget(row)
            row.changed.connect(self.update_state)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Название в Xbox и Finder · автоматически")
        self.name.setClearButtonEnabled(True)
        self.name.textChanged.connect(self.update_state)
        form.addWidget(self.name)
        self.trim = QCheckBox("Убрать пустое место в конце образа")
        self.trim.setChecked(True)
        self.trim.toggled.connect(self.update_state)
        form.addWidget(self.trim)
        main.addStretch()
        self.status = label("", "muted")
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        main.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        main.addWidget(self.bar)
        line = QHBoxLayout()
        self.clock = label("", "mark")
        line.addWidget(self.clock, 1)
        self.open = button("Открыть в Finder", self.reveal)
        self.stop = button("Отменить", self.cancel)
        self.start = button("Подготовить игру", self.begin)
        self.start.setObjectName("primary")
        for b in (self.open, self.stop, self.start):
            line.addWidget(b)
        main.addLayout(line)
        self.stop.hide()
        self.mode(False)
        self.out.put(self.settings.value("output", ""))

    def mode(self, two, folder=False):
        self.folder.setChecked(folder)
        self.a.setVisible(not folder)
        self.src.setVisible(folder)
        self.trim.setVisible(not folder)
        self.one.setChecked(not two and not folder)
        self.two.setChecked(two)
        self.b.setVisible(two)
        self.roles.setVisible(two)
        self.a.caption.setText("Диск 1" if two else "Игровой диск")
        self.update_state()
        QTimer.singleShot(0, self.adjustSize)

    def update_state(self, *args):
        self.open.hide()
        self.clock.clear()
        self.bar.setValue(0)
        folder = self.folder.isChecked()
        source = self.src.path if folder else self.a.path
        ready = bool(
            source and self.out.path and (not self.two.isChecked() or self.b.path)
        )
        self.start.setEnabled(ready)
        title = self.name.text().strip() or "Название игры"
        self.status.setText(
            f"Результат · {title} / Title ID / 00007000"
            if ready
            else (
                "Выберите папку с default.xex и место для результата вне неё."
                if folder
                else "Выберите образы и папку для результата. Исходные файлы сохранятся."
            )
        )

    def rename_package(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Выберите файл рядом с папкой .data в 00007000"
        )
        if not path:
            return
        name, ok = QInputDialog.getText(
            self,
            "Переименовать GOD",
            "Название в меню Xbox (до 63 символов)",
            text=self.name.text(),
        )
        if not ok:
            return
        try:
            target = rename_god(path, name)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "Не удалось изменить название", str(exc))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.parent)))
        QMessageBox.information(
            self,
            "Копия готова",
            f"Замените в 00007000 только файл {target.name}. Сохраните исходный заголовок. Папку .data оставьте на месте.\n\n{target}",
        )

    def guide(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Инструкция · DiscPort")
        dlg.resize(600, 550)
        col = QVBoxLayout(dlg)
        doc = QTextBrowser()
        doc.setHtml(GUIDE)
        col.addWidget(doc)
        col.addWidget(button("Закрыть", dlg.accept))
        dlg.exec()

    def begin(self):
        if self.job:
            return
        paths = [self.a.path]
        mode = "single"
        if self.folder.isChecked():
            paths = [self.src.path]
            mode = "folder"
        elif self.two.isChecked():
            paths.append(self.b.path)
            mode = ["auto", "install", "reverse", "both"][self.roles.currentIndex()]
        self.settings.setValue("output", str(self.out.path))
        self.open.hide()
        self.start.hide()
        self.stop.show()
        self.stop.setEnabled(True)
        self.rename_button.setEnabled(False)
        self.form.setEnabled(False)
        self.bar.setRange(0, 0)
        self.job = Job(
            (mode, paths, self.out.path, self.trim.isChecked(), self.name.text())
        )
        self.job.message.connect(self.status.setText)
        self.job.finished.connect(self.finish)
        self.t0 = time.monotonic()
        self.tick()
        self.timer.start(500)
        self.job.start()

    def tick(self):
        elapsed = int(time.monotonic() - self.t0)
        self.clock.setText(f"{elapsed // 60:02}:{elapsed % 60:02}")

    def finish(self):
        self.timer.stop()
        self.result = self.job.result
        self.bar.setRange(0, 100)
        self.bar.setValue(100 if self.result else 0)
        self.status.setText(
            f"Готово · Откройте «{self.result.name}» и скопируйте папку с Title ID в Hdd1/Content/0000000000000000/"
            if self.result
            else self.job.error
        )
        self.job.deleteLater()
        self.job = None
        self.open.setVisible(bool(self.result))
        self.stop.hide()
        self.start.show()
        self.rename_button.setEnabled(True)
        self.form.setEnabled(True)

    def reveal(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.result)))

    def cancel(self):
        if self.job:
            self.job.stop.set()
            self.stop.setEnabled(False)
            self.status.setText("Удаляю временные файлы…")

    def closeEvent(self, event):
        if self.job:
            self.cancel()
            event.ignore()
        else:
            event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = Window()
    window.show()
    sys.exit(app.exec())
