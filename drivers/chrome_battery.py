"""Read the Chrome EC's LPC/eSPI battery window. Never issue EC commands."""

BASE = 0x900


def decode(flags, voltage, rate, charge, design, full, cycles):
    if flags & 0x80 or flags == 0xff:
        raise ValueError("invalid EC flags")
    result = dict(present=int(bool(flags & 2)), online=int(bool(flags & 1)),
                  critical=bool(flags & 16), status="Unknown")
    if not result["present"]:
        return result
    if flags & 0x60 or flags & 12 == 12:
        result["error"] = "EC reports invalid data or battery cutoff"
        return result
    if 0 < full < 65535 and 0 <= charge < 65535 and charge <= full * 11 // 10:
        result.update(charge_now=charge * 1000, charge_full=full * 1000,
                      capacity=min(100, (charge * 100 + full // 2) // full))
    if 0 < design < 65535:
        result["charge_full_design"] = design * 1000
    if 0 < voltage < 65535:
        result["voltage_now"] = voltage * 1000
    if 0 <= cycles < 65535:
        result["cycle_count"] = cycles
    if 0 <= rate < 65535:
        result["current_now"] = rate * 1000
    if flags & 8:
        result["status"] = "Charging"
    elif flags & 4:
        result["status"] = "Discharging"
    elif result["online"]:
        result["status"] = "Full" if result.get("capacity") == 100 else "Not charging"
    return result


class Battery:
    def __init__(self, hw, registry):
        self.hw = hw
        self.version = 0
        self.next_read = 0
        self.cache = {"status": "Unknown", "error": "No Chrome EC detected"}
        product, board = hw.board_info()
        hints = registry.acpi.get("literal_hid_hints", ())
        if not (registry.flags & 128 or "GOOG0004" in hints or
                any(s in (product + " " + board).lower() for s in ("rull", "ruken"))):
            return
        try:
            registry.resources.claim("chrome-ec", "port", BASE + 0x20, 0x40)
            if (self.byte(0x20), self.byte(0x21)) != (69, 67):
                registry.resources.release("chrome-ec")
                return
            version = self.byte(0x24)
            if version in (0, 255):
                self.cache["error"] = "Chrome EC battery map unavailable"
                registry.resources.release("chrome-ec")
                return
            self.version = version
        except (ValueError, OSError) as ex:
            self.cache["error"] = str(ex)

    def byte(self, offset):
        return self.hw.port(BASE + offset, 1)

    def sample(self):
        # Two matching reads avoid combining bytes from two EC updates.
        return bytes(self.byte(i) for i in range(0x40, 0x60))

    def read(self):
        now = self.hw.ticks_ms()
        if not self.version or now < self.next_read:
            return self.cache
        self.next_read = now + 2000
        try:
            a = self.sample()
            for _ in range(3):
                b = self.sample()
                if a == b:
                    values = [int.from_bytes(b[i:i+4], "little") for i in (0,4,8,16,24,28)]
                    self.cache = decode(b[12], *values)
                    break
                a = b
            else:
                raise ValueError("Chrome EC readings unstable")
        except (ValueError, OSError) as err:
            self.cache = dict(status="Unknown", error=str(err))
        return self.cache


def install(fs, battery):
    root = "/sys/class/power_supply"
    fs.mkdir(root)
    if not battery.version:
        return
    for name, fields in (("AC", ("online",)), ("BAT0", (
            "present", "status", "capacity", "voltage_now", "current_now", "charge_now",
            "charge_full", "charge_full_design", "cycle_count"))):
        base = root + "/" + name
        fs.mkdir(base)
        fs.virtual(base + "/type", lambda name=name: "Mains\n" if name == "AC" else "Battery\n")
        for field in fields:
            fs.virtual(base + "/" + field,
                       lambda key=field: str(battery.read().get(key, "unknown")) + "\n")
