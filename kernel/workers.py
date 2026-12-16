"""Driver lifecycle. Workers cannot publish DMA requests or write registers."""


class Worker:
    def __init__(self, name, module):
        self.name, self.module = name, module
        self.geometry = None
        self.start()

    def start(self):
        from kernel.ipc import Channel

        self.channel = Channel("drv-" + self.name, "from drivers.%s import main; main()" % self.module)
        self.pid = self.channel.pid

    def call(self, op, args):
        try:
            value = self.channel.call(op, args)
        except (RuntimeError, OSError):
            # Only pure protocol preparation and input decoding are replayable.
            # Device submission is performed exactly once by the transport.
            self.channel.close()
            self.start()
            if self.geometry and op != "reset":
                self.channel.call("reset", self.geometry)
            value = self.channel.call(op, args)
        if op == "reset":
            self.geometry = args
        return value


storage = input_driver = None


def start():
    global storage, input_driver
    storage = Worker("block", "protocol")
    input_driver = Worker("input", "input_worker")


def protected(pid):
    return any(worker and worker.pid == pid for worker in (storage, input_driver))


def protocol(op, *args):
    ok, value = storage.call(op, args)
    if not ok:
        raise OSError(value)
    return value


class ConsoleKeys:
    def feed(self, byte):
        return input_driver.call("console", (byte,))
