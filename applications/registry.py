"""Application ID, name, summary, category, icon color, size, entry point."""

from applications.terminal import Terminal
from applications.documents import Files, Editor
from applications.system import Monitor, Settings, Calculator, About
from applications.disk import DiskManager
from desktop.art import COLORS

registry = (
    ("pyterminal", "PyTerminal", "Run commands and Python", "System", COLORS[0], (660, 425), Terminal),
    ("pyfiles", "PyFiles", "Browse files and volumes", "Utilities", COLORS[1], (680, 510), Files),
    ("pyedit", "PyEdit", "Write text and Python code", "Accessories", COLORS[2], (640, 455), Editor),
    ("pytop", "PyTop", "Inspect memory and tasks", "System", COLORS[3], (630, 480), Monitor),
    ("pysettings", "PySettings", "Personalize the desktop", "System", COLORS[4], (630, 500), Settings),
    (
        "pycalculator",
        "Calculator",
        "Calculate with decimals",
        "Accessories",
        COLORS[5],
        (420, 430),
        Calculator,
    ),
    ("about", "About PyOS", "System and build information", "System", COLORS[6], (570, 410), About),
    ("pydisk", "PyDisk", "Inspect disks and partitions", "System", COLORS[7], (680, 470), DiskManager),
)
