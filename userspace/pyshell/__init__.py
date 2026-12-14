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
                while j < len(line) and (line[j].isalnum() or line[j] == "_"):
                    j += 1
            if j == i + 1:
                word += "$"
            else:
                word += env.get(line[i + 1:j], "")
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
        context.stdout.write("unknown command: " + argv[0] + "\n")
        return 127
    try:
        result = command(argv[1:], context)
        return 0 if result is None else result
    except (OSError, ValueError, TypeError, MemoryError) as error:
        context.stdout.write(argv[0] + ": " + str(error) + "\n")
        return 1
    except Exception as error:
        context.log.log("ERROR", argv[0] + ": " + str(error))
        import sys
        sys.print_exception(error)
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
                status = dispatch(split(line, c.env), c)
            except ValueError as error:
                c.stdout.write("parse: " + str(error) + "\n")
                status = 2
            c.env["?"] = str(status)
