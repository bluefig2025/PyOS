import pyhal
from kernel.scheduler import Scheduler
from kernel.console import Console
from kernel.logging import Logger
from kernel.vfs import VFS


class Context:
    def __init__(self):
        self.scheduler = Scheduler(pyhal.ticks_ms)
        self.stdout = Console(self.scheduler)
        self.log = Logger(pyhal.ticks_ms, self.stdout.write, debug=bool(pyhal.DEBUG_LOGGING))
        self.fs = VFS()
        self.env = {"HOSTNAME": "pyos", "HOME": "/home/user", "PATH": "/bin:/usr/bin", "USER": "user", "?": "0"}
        self.commands = {}


def initialize():
    context = Context()
    context.log.log("INFO", "Python kernel started: PyOS " + pyhal.VERSION)
    context.log.log("INFO", "Framebuffer console initialized" if context.stdout.framebuffer.width else "Serial console only; no supported GOP framebuffer")
    context.log.log("INFO", "CPU vendor: " + pyhal.vendor())
    context.log.log("DEBUG", "Build profile: " + pyhal.BUILD_TYPE + "; runtime heap bytes: " + str(pyhal.memory()[3]))
    before = pyhal.ticks_ms()
    while pyhal.ticks_ms() == before:
        pyhal.idle()
    context.log.log("INFO", "Hardware timer ticks advance")
    return context
