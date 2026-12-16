"""PyDriver. A binding owns its claims until quiesced."""


class Resources:
    def __init__(self):
        self.items = []

    def claim(self, owner, kind, start, length=1, shared=False):
        end = start + length
        if start < 0 or length <= 0 or end > dict(port=65536, irq=256).get(kind, 1 << 64):
            raise ValueError("invalid " + kind + " range")
        for o, k, a, b, s in self.items:
            if k == kind and start < b and a < end and not (shared and s and a == start and b == end):
                raise OSError("%s conflict with %s at %x" % (kind, o, a))
        self.items.append((owner, kind, start, end, shared))

    def release(self, owner):
        self.items = [r for r in self.items if r[0] != owner]

    def report(self, owner=None):
        return "".join(
            "%s %s %x-%x\n" % (o, k, a, b - 1)
            for o, k, a, b, _ in self.items
            if owner is None or o == owner
        )


class Device:
    def __init__(self, name, bus, kind, parent=None):
        self.name, self.bus, self.kind, self.parent = name, bus, kind, parent
        self.driver = self.instance = None
        self.state = "DISCOVERED"
        self.error = ""
        self.caps = []


class Registry:
    def __init__(self, log):
        self.devices = {}
        self.buses = {}
        self.drivers = {}
        self.resources = Resources()
        self.log = log
        self.ready = False

    def bus(self, name, parent=None):
        if name in self.buses:
            raise ValueError("duplicate bus")
        self.buses[name] = parent

    def add(self, d):
        if d.bus not in self.buses or d.name in self.devices:
            raise ValueError("invalid device " + d.name)
        self.devices[d.name] = d
        d.state = "UNBOUND"
        return d

    def register(self, driver):
        if driver.name in self.drivers:
            raise ValueError("duplicate driver")
        self.drivers[driver.name] = driver

    def bind(self, d):
        if d.state != "UNBOUND":
            return
        for driver in self.drivers.values():
            if not driver.match(d):
                continue
            d.state = "PROBING"
            try:
                d.instance = driver(d, self)
                d.instance.start()
                d.state = "ACTIVE"
                d.driver = driver.name
            except Exception as ex:
                d.state = "FAILED"
                d.error = str(ex)
                try:
                    if d.instance:
                        d.instance.stop()
                    self.resources.release(d.name)
                except Exception as err:
                    d.error += "; resources quarantined: " + str(err)
                self.log("ERROR", d.name + " " + driver.name + ": " + d.error)
            return

    def unbind(self, d):
        if not d.instance or d.state != "ACTIVE":
            raise OSError("cannot detach")
        d.instance.stop()
        self.resources.release(d.name)
        d.driver = d.instance = None
        d.state = "UNBOUND"


def wait(condition, reason, timeout=1500):
    import pyhal

    start = pyhal.ticks_ms()
    for _ in range(2000000):
        if condition():
            return
        if pyhal.ticks_ms() - start >= timeout:
            break
    raise OSError(reason + " timeout")
