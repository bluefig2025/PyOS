"""PyShell: quoting, variables and registered Python commands."""


def split(line, env=None):
    env = env or {}
    args, word, quote, active, i = [], "", "", False, 0
    while i < len(line):
        char = line[i]
        if char == "\\" and quote != "'":
            i += 1
            if i == len(line):
                raise ValueError("trailing escape")
            if quote == '"' and line[i] not in '\\$"':
                word += "\\"
            word += line[i]
            active = True
        elif char in ("'", '"'):
            if not quote:
                quote, active = char, True
            elif quote == char:
                quote = ""
            else:
                word += char
        elif char == "$" and quote != "'":
            j = i + 1
            if j < len(line) and line[j] == "?":
                j += 1
            else:
                while j < len(line) and (line[j].isalpha() or line[j].isdigit() or line[j] == "_"):
                    j += 1
            if j == i + 1:
                word += "$"
            else:
                word += env.get(line[i + 1 : j], "")
                i = j - 1
            active = True
        elif char.isspace() and not quote:
            if active:
                args.append(word)
                word, active = "", False
        elif char in "|<>" and not quote:
            raise ValueError("pipes and redirection are unsupported")
        else:
            word += char
            active = True
        i += 1
    if quote:
        raise ValueError("unclosed quote")
    if active:
        args.append(word)
    return args


def dispatch(argv, context):
    if not argv:
        return 0
    command = context.commands.get(argv[0])
    if command is None:
        if hasattr(context, "fs"):
            paths = [""] if "/" in argv[0] else [p + "/" for p in context.env.get("PATH", "").split(":")]
            for prefix in paths:
                path = prefix + argv[0]
                if context.fs.exists(path) and path.endswith(".py"):
                    return dispatch(["python", path] + argv[1:], context)
        getattr(context, "stderr", context.stdout).write("unknown command: " + argv[0] + "\n")
        return 127
    try:
        result = command(argv[1:], context)
        return 0 if result is None else result
    except (OSError, ValueError, TypeError, MemoryError) as error:
        getattr(context, "stderr", context.stdout).write(argv[0] + ": " + str(error) + "\n")
        return 1
    except Exception as error:
        context.log.log("ERROR", argv[0] + ": " + str(error))
        import sys

        __import__("traceback").print_exception(error)
        return 1


class Shell:
    def __init__(self, context):
        self.context, self.history = context, []

    def run(self):
        c = self.context
        c.stdout.write("Welcome to PyOS " + __import__("pyhal").VERSION + "\n")
        while True:
            line = c.stdout.readline("pyos:%s$ " % c.fs.cwd, self.history)
            if line:
                self.history.append(line)
                if len(self.history) > 64:
                    self.history.pop(0)
            try:
                status = run_line(line, c)
            except (ValueError, OSError, MemoryError) as error:
                c.stdout.write("parse: " + str(error) + "\n")
                status = 2
            c.env["?"] = str(status)


def matches(pattern, name):
    # Linear wildcard matcher with backtracking to the latest star.
    i = j = 0
    star = -1
    while j < len(name):
        if i < len(pattern) and pattern[i] in ("?", name[j]):
            i += 1
            j += 1
        elif i < len(pattern) and pattern[i] == "*":
            star = i
            i += 1
            mark = j
        elif star >= 0:
            mark += 1
            j = mark
            i = star + 1
        else:
            return False
    return all(c == "*" for c in pattern[i:])


def tokens(line, c):
    start = 0
    quote = ""
    escaped = literal = False
    i = 0
    while i <= len(line):
        ch = line[i] if i < len(line) else " "
        if escaped:
            escaped = False
        elif ch == "\\" and quote != "'":
            escaped = True
            literal = True
        elif quote:
            if ch == quote:
                quote = ""
        elif ch in "'\"":
            quote = ch
            literal = True
        elif ch.isspace() or ch in "<>|":
            if i > start:
                word = split(line[start:i], c.env)[0]
                expanded = []
                if not literal and ("*" in word or "?" in word):
                    j = word.rfind("/") + 1
                    expanded = [
                        word[:j] + n
                        for n in c.fs.listdir(word[:j] or ".")
                        if matches(word[j:], n) and (not n.startswith(".") or word[j:].startswith("."))
                    ]
                for w in expanded or [word]:
                    yield "", w
            if not ch.isspace():
                if ch == ">" and line[i : i + 2] == ">>":
                    ch = ">>"
                    i += 1
                yield ch, ""
            start = i + 1
            literal = False
        i += 1
    if quote:
        raise ValueError("unclosed quote")
    if start < len(line):
        raise ValueError("trailing escape")


class Pipe:
    def __init__(self, data=""):
        self.data = data

    def write(self, text):
        if len(self.data) + len(text) > 1048576:
            raise OSError("pipeline buffer full")
        self.data += text


class StreamEndpoint:
    def __init__(self, source=None, sink=None):
        self.source = source.encode() if source is not None else b""
        self.sink = sink

    def read(self, offset, size):
        return self.source[offset : offset + size]

    def write(self, data):
        self.sink.write(data.decode())
        return len(data)


def run_line(line, c):
    original = c.stdout
    c.stderr = original
    argv = []
    source = target = op = None
    stream = None
    for kind, value in list(tokens(line, c)) + [("end", "")]:
        if op:
            if kind:
                raise ValueError("redirection needs path")
            if op == "<":
                source = value
            else:
                target = value, op
            op = None
        elif not kind:
            argv.append(value)
        elif kind in (">", ">>", "<"):
            op = kind
        else:
            if not argv:
                if kind == "end" and not line.strip():
                    return 0
                raise ValueError("empty command")
            if source:
                fd = c.fd.open(source)
                try:
                    data = c.fd.read(fd, 1048577)
                    if len(data) > 1048576:
                        raise OSError("redirection input too large")
                    stream = data.decode()
                finally:
                    c.fd.close(fd)
            capture = Pipe() if target or kind == "|" else None
            c.stdin = stream
            saved = {}
            try:
                if stream is not None or capture:
                    from kernel.descriptors import Description

                    table = c.fd.table
                    if stream is not None:
                        saved[0] = table.get(0)
                        table[0] = Description(None, "r", StreamEndpoint(source=stream))
                    if capture:
                        saved[1] = table.get(1)
                        table[1] = Description(None, "w", StreamEndpoint(sink=capture))
                        c.stdout = capture
                status = dispatch(argv, c)
            finally:
                c.stdout = original
                c.stdin = None
                for number, desc in saved.items():
                    if number in table:
                        c.fd.close(number)
                    if desc is not None:
                        table[number] = desc
            if target and not status:
                path, mode = target
                old = c.fs.read(path) if mode == ">>" and c.fs.exists(path) else ""
                c.fs.write(path, old + capture.data)
            stream = capture.data if capture and not target else ""
            argv = []
            source = target = None
    return status
