"""ACPI fixed power button, polled without installing an SCI interrupt route."""

BUTTON = 1 << 8


class PowerButton:
    def __init__(self, hw):
        self.hw = hw
        self.active = False
        self.state = "unavailable"
        self.count = self.next_check = 0
        self.last = -500

    def start(self, registry):
        f = registry.acpi.get("power")
        if registry.flags & 262144:
            self.state = "disabled"
            return
        if not f or f["flags"] & (1 << 20) or f["secondary"]:
            return
        # Only support the standard x86 PM1a I/O register layout. No guessed
        # port addresses, sleep control writes or vendor-specific EC commands.
        ev, ctrl = f["events"], f["control"]
        if (f["event_bytes"] != 4 or f["control_bytes"] != 2 or
                not 0x100 <= ev <= 0xfffc or not 0x100 <= ctrl <= 0xfffe or
                ev & 1 or ctrl & 1):
            return
        claims = registry.resources
        claims.claim("power-button", "port", ev, 4)
        claims.claim("power-button", "port", ctrl, 2)
        port = self.hw.port
        control = port(ctrl, 2)
        if control == 0xffff:
            return
        if not control & 1:
            self.state = "firmware owns power button"
            if f["smi"] != 0xb2 or not f["enable"]:
                return
            claims.claim("power-button", "port", f["smi"])
            port(f["smi"], 1, f["enable"])
            start = self.hw.ticks_ms()
            for _ in range(100000):
                control = port(ctrl, 2)
                if control == 0xffff:
                    return
                if control & 1:
                    break
                if self.hw.ticks_ms() - start >= 500:
                    return
            else:
                return
        if f["flags"] & 16:
            self.state = "ACPI control method required"
            return
        # PyOS leaves the SCI route masked and polls the status latch. Some
        # platforms (including Q35 in QEMU) require the source enabled too.
        enabled = port(ev + 2, 2)
        if enabled == 0xffff or port(ev, 2) == 0xffff:
            return
        port(ev, 2, BUTTON)
        if not enabled & BUTTON:
            port(ev + 2, 2, enabled | BUTTON)
        self.events = ev
        self.active = True
        self.state = "ACPI fixed button"

    def poll(self, now):
        if not self.active or now < self.next_check:
            return False
        self.next_check = now + 30
        status = self.hw.port(self.events, 2)
        if status == 0xffff:
            self.state = "PM1 unavailable"
            self.active = False
            return False
        if not status & BUTTON:
            return False
        self.hw.port(self.events, 2, BUTTON)
        if now - self.last < 500:
            return False
        self.last = now
        self.count += 1
        return True
