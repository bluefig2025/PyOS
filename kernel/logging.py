LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


class Logger:
    def __init__(self, clock, output, limit=256, debug=True):
        self.clock, self.output, self.limit = clock, output, limit
        self.entries = []
        self.debug = debug

    def log(self, level, message):
        if level not in LEVELS:
            raise ValueError("unknown log level")
        if level == "DEBUG" and not self.debug:
            return
        line = "[%d] %s %s" % (self.clock(), level, message)
        self.entries.append(line)
        if len(self.entries) > self.limit:
            self.entries.pop(0)
        self.output(line + "\n")

    def read(self):
        return "\n".join(self.entries) + "\n"
