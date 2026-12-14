_console = None


def bind(console):
    global _console
    _console = console


def write(text):
    _console.write(text)


def clear():
    _console.clear()
