#!/bin/python
"""PyNano. A small single-buffer editor for PyOS terminal devices."""
import os, sys, termios, tty


def load(path):
    if os.path.islink(path):
        raise ValueError("open the link target directly")
    if not os.path.exists(path):
        return ""
    with open(path) as f:
        data = f.read(131073)
        if len(data) > 131072:
            raise ValueError("128K character limit")
        return data


def save(path, data):
    temp = path + ".pynano-" + str(os.getpid())
    with open(temp, "x") as f:
        f.write(data)
        if os.path.exists(path):
            os.chmod(temp, os.stat(path).st_mode & 0o777)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def edit(path):
    original = data = load(path)
    pos = 0
    undo = []
    redo = []
    clip = msg = ""
    saved = termios.tcgetattr(0)

    def key():
        return os.read(0, 1).decode(errors="replace")

    def ask(question):
        answer = ""
        while True:
            print("\r" + question + answer + " ", end="", flush=True)
            k = key()
            if k in "\r\n":
                return answer
            if k == "\x1b":
                return ""
            if k in "\x7f\b":
                answer = answer[:-1]
            elif k.isprintable():
                answer += k

    try:
        tty.setraw(0)
        while True:
            rows, cols = termios.tcgetwinsize(0)
            h = max(3, rows - 4)
            w = max(16, cols - 2)
            line = data.count("\n", 0, pos)
            start = data.rfind("\n", 0, pos) + 1
            end = data.find("\n", pos)
            if end < 0:
                end = len(data)
            col = pos - start
            top = max(0, line - h + 1)
            left = max(0, col - w + 1)
            view = [s[left : left + w] for s in data.split("\n")[top : top + h]]
            view[line - top] = view[line - top][: col - left] + "|" + view[line - top][col - left :]
            print(
                "\x1b[2J\x1b[H"
                + "PyNano  "
                + path
                + (" *" if original != data else "")
                + "\r\n"
                + "\r\n".join(view)
                + f"\r\nLn {line+1} Col {col+1}  {msg}\r\n^O Save   ^X Exit   ^W Find   ^K Cut   ^U Paste   ^Z Undo   ^Y Redo\r\n",
                end="",
                flush=True,
            )
            k = key()
            msg = ""
            if k == "\x18":
                if data == original or ask("Discard changes? Type yes: ") == "yes":
                    return
                continue
            if k in ("\x0f", "\x13"):
                try:
                    if k == "\x13":
                        path = ask("Save as: ") or path
                    save(path, data)
                    original = data
                    msg = "Saved"
                except OSError as e:
                    msg = str(e)
                continue
            if k == "\x17":
                needle = ask("Find: ")
                index = data.find(needle, pos + 1)
                if index < 0:
                    index = data.find(needle)
                if index >= 0:
                    pos = index
                else:
                    msg = "No match"
                continue
            if k in ("\x1a", "\x19"):
                src, dst = (undo, redo) if k == "\x1a" else (redo, undo)
                if src:
                    dst.append((data, pos))
                    data, pos = src.pop()
                continue
            if k == "\x1b" and key() == "[":
                k = {"A": "\x10", "B": "\x0e", "C": "\x06", "D": "\x02"}.get(key(), "")
            if k in ("\x01", "\x05", "\x02", "\x06", "\x10", "\x0e"):
                prev = data.rfind("\n", 0, max(start - 1, 0)) + 1
                nxt = data.find("\n", end + 1)
                pos = {
                    "\x01": start,
                    "\x05": end,
                    "\x02": max(0, pos - 1),
                    "\x06": min(len(data), pos + 1),
                    "\x10": max(0, min(start - 1, prev + col)),
                    "\x0e": min(nxt if nxt >= 0 else len(data), end + 1 + col),
                }[k]
                continue
            if k == "\x03":
                clip = data[start : end + 1]
                continue
            before = (data, pos)
            if k == "\x0b":
                clip = data[start : end + 1]
                data = data[:start] + data[end + 1 :]
                pos = start
            elif k in ("\x7f", "\b") and pos:
                data = data[: pos - 1] + data[pos:]
                pos -= 1
            elif k == "\x1c":
                word = ask("Replace: ")
                if word:
                    data = data.replace(word, ask("With: "))
                    pos = min(pos, len(data))
            else:
                s = {"\x15": clip, "\r": "\n", "\n": "\n"}.get(k, k if k.isprintable() else "")
                data = data[:pos] + s + data[pos:]
                pos += len(s)
            if len(data) > 131072:
                data, pos = before
                msg = "Buffer full"
            elif before[0] != data:
                undo = (undo + [before])[-24:]
                redo = []
    finally:
        termios.tcsetattr(0, termios.TCSANOW, saved)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: nano FILE")
    if sys.argv[1] == "--version":
        print("PyNano 26.0")
    else:
        edit(sys.argv[1])
