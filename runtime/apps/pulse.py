"""PySide6 sample. Hash a line of text on a worker thread."""

from hashlib import sha256
import queue
import threading
import sys
from PySide6.QtCore import QTimer, qVersion
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
)

app = QApplication(sys.argv)
window = QWidget()
window.setWindowTitle("Fingerprint")
layout = QVBoxLayout(window)
layout.setContentsMargins(32, 24, 32, 26)
layout.setSpacing(12)


def label(text, name):
    item = QLabel(text)
    item.setObjectName(name)
    layout.addWidget(item)
    return item


label("PYOS    /    DEVELOPER TOOLS", "kicker")
label("SHA-256 fingerprint", "title")
row = QHBoxLayout()
field = QLineEdit("Hello from PyOS")
button = QPushButton("Calculate")
row.addWidget(field)
row.addWidget(button)
layout.addLayout(row)
digest = label("", "digest")
detail = label("", "detail")
results = queue.Queue()


def calculate():
    data = field.text().encode()
    button.setEnabled(False)

    def work():
        results.put((len(data), sha256(data).hexdigest()))

    threading.Thread(target=work).start()


def show_result():
    if not results.empty():
        size, value = results.get()
        digest.setText(value[:32] + "\n" + value[32:])
        detail.setText(
            f"{size} bytes    /    Python {sys.version.split()[0]}    /    Qt {qVersion()}    /    PySide6"
        )
        button.setEnabled(True)
        print("SHA256", value)


timer = QTimer()
timer.timeout.connect(show_result)
timer.start(80)
field.returnPressed.connect(calculate)
button.clicked.connect(calculate)
window.show()
calculate()
sys.exit(app.exec())
