"""Application ID, name, summary, category, icon color, size, entry point."""

from desktop.client import Client
from desktop.art import COLORS

registry = (
    ("pyterminal", "PyTerminal", "Run commands and Python", "System", COLORS[0], (660, 425), Client),
    ("pyfiles", "PyFiles", "Browse files and volumes", "Utilities", COLORS[1], (680, 510), Client),
    ("pyedit", "PyEdit", "Write text and Python code", "Accessories", COLORS[2], (640, 455), Client),
    ("pytop", "PyTop", "Inspect memory and tasks", "System", COLORS[3], (630, 480), Client),
    ("pysettings", "PySettings", "Personalize the desktop", "System", COLORS[4], (630, 500), Client),
    (
        "pycalculator",
        "Calculator",
        "Calculate with decimals",
        "Accessories",
        COLORS[5],
        (420, 430),
        Client,
    ),
    ("about", "About PyOS", "System and build information", "System", COLORS[6], (570, 410), Client),
    ("pydisk", "PyDisk", "Inspect disks and partitions", "System", COLORS[7], (680, 470), Client),
)
