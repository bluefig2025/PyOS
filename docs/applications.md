# Writing a Python application

Start the full or desktop profile and open PyTerminal. Save this example as `/home/user/hello.py` in PyEdit.

~~~python
from PySide6.QtWidgets import QApplication, QPushButton

app = QApplication([])
button = QPushButton("Close this window")
button.clicked.connect(button.close)
button.show()
app.exec()
~~~

Run `python3 /home/user/hello.py` from the X session. The application connects to the existing display with Qt's default widget style. Keep long work off the GUI event loop, stop idle timers, invalidate only changed areas and handle close requests. Use a regular account and write only to the selected home or temporary directory. On live media, home may be volatile.

Use `python` for the smaller isolated interpreter and `python3` for the packaged native runtime. `/bin/python3t` has a separate free-threaded ABI. Extensions built for ordinary CPython cannot be assumed to work there. Use the classic desktop only for the original fallback APIs.

To integrate an app, review `runtime/apps/bundle.py`, `runtime/apps/commands.c`, `applications/registry.py` and the X session launch path. Include the right profiles, notices, dependencies and icons. Register with PyWM only where the executable exists. Test startup, input, resize, close and relaunch with `--user` and with the privileged testing session. For details see [application development](application-development.md) and [PyBrowser](pybrowser.md).
