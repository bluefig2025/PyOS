from userspace.pyshell import run_line
from kernel import processes
import pyhal


class Session:
    def __init__(self, desktop):
        self.desktop = desktop
        self.context = desktop.context
        self.fs = self.context.fs
        self.changed = False
        self.stdout = self
        from kernel.devfs import Endpoint, Descriptors

        self.hw = self.context.hw
        self.fd = Descriptors(self.fs, Endpoint(self.context, "console", console=self))
        self.log, self.scheduler, self.commands = (
            self.context.log,
            self.context.scheduler,
            self.context.commands,
        )
        self.env = self.context.env.copy()
        self.cwd = self.fs.cwd
        self.fs.retain(self.cwd)
        self.output = (
            "PyOS "
            + self.fs.read("/sys/version").strip()
            + "    |    PyShell\nType help for commands.\n\n"
        )
        self.offset = 0
        self.repl = self.job = None
        self.printed = 0
        self.block = ""

    def update(self, now):
        if self.job is None:
            if self.repl is None:
                return
            try:
                if processes.status(self.repl)[2] == "input":
                    return
            except ValueError:
                pass
            self.job = self.repl
        try:
            p = processes.status(self.job)
            if p[2] in ("ready", "sleeping", "request"):
                if len(p[10]) > self.printed:
                    processes.display(p, self, self.printed)
                    self.printed = len(p[10])
                return
            self.job = None
            if p[2] == "input":
                processes.display(p, self, self.printed)
            else:
                self.repl = None
                self.block = ""
                self.env["?"] = str(processes.collect(p, self, self.printed))
        except (ValueError, OSError) as error:
            self.job = self.repl = None
            self.write(str(error) + "\n")
        if self.output and not self.output.endswith("\n"):
            self.write("\n")
        self.printed = 0
        self.invalidate()

    def prompt(self):
        if self.job is not None:
            return "[PID %d] Ctrl+C to stop " % self.job
        return (
            ("... " if self.block else ">>> ") if self.repl is not None else "pyos:%s$ " % self.cwd
        )

    def clear(self):
        self.output = ""
        self.offset = 0

    def write(self, s):
        self.output = (self.output + s)[-24576:]
        self.invalidate()

    def run(self, source):
        self.write(self.prompt() + source + "\n")
        self.offset = 0
        old = self.fs.cwd
        try:
            self.fs.chdir(self.cwd)
            if self.repl is not None:
                if self.block or source.endswith(":"):
                    if source:
                        self.block += source + "\n"
                        return
                    source, self.block = self.block, ""
                if source:
                    processes.line_input(self.repl, source + "\n")
                    self.job = self.repl
                return
            if source.strip() in ("python3", "python3t"):
                from kernel import elf

                self.repl = elf.create(
                    [], self, exe=elf.FREE if source.strip() == "python3t" else elf.EXE
                ).pid
                self.job = self.repl
                self.write("CPython with shared libraries   |   Ctrl+D to return\n")
            elif source.strip() == "python":
                self.repl = processes.launch([], self, True)
                self.job = self.repl
                self.write(
                    "CPython " + processes.PYTHON_VERSION + " in user mode   |   Ctrl+D to return\n"
                )
            else:
                self.env["?"] = str(run_line(source, self))
                self.fs.release(self.cwd)
                self.cwd = self.fs.cwd
                self.fs.retain(self.cwd)
        except Exception as err:
            self.write(str(err) + "\n")
            self.env["?"] = "2"
            if not self.fs.exists(self.cwd):
                self.cwd = "/"
        finally:
            self.fs.cwd = old if self.fs.exists(old) else "/"
            if self.output and not self.output.endswith("\n"):
                self.write("\n")

    def invalidate(self):
        self.changed = True

    def snapshot(self):
        self.changed = False
        return self.output, self.prompt(), self.job

    def control(self, op, source):
        if op == "run":
            if self.job is None:
                self.run(source)
        elif op == "cancel" and self.job is not None:
            processes.discard(self.job)
            self.job = self.repl = None
            self.block = ""
            self.printed = 0
            self.env["?"] = "130"
            self.write("^C\n")
        elif op == "cancel":
            self.block = ""
            self.write("^C\n")
        elif op == "eof" and self.repl is not None:
            processes.discard(self.repl)
            self.repl = None
            self.block = ""
        elif op == "clear":
            self.clear()
        return self.snapshot()

    def destroy(self):
        pid = self.job or self.repl
        if pid:
            processes.discard(pid)
        self.fs.release(self.cwd)
        for fd in list(self.fd.table):
            self.fd.close(fd)
