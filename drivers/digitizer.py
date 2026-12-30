"""Bounded HID short-item decoder for touch and mouse reports."""

USAGES = {
    (1, 48): "x", (1, 49): "y", (9, 1): "button", (9, 2): "right",
    (13, 66): "tip", (13, 71): "confidence", (13, 81): "id",
    (13, 84): "contacts", (13, 86): "scan",
}


class Reports:
    def __init__(self, descriptor, screen):
        self.screen = screen
        self.fields, self.sizes = {}, {}
        self.numbered = False
        self.input_mode = self.pending = None
        self.max_seen = 0
        state, stack, usages, collections = {}, [], [], []
        features, modes = {}, []
        index = finger = 0
        while index < len(descriptor):
            head = descriptor[index]
            size = (0, 1, 2, 4)[head & 3]
            index += 1
            if head == 254 or index + size > len(descriptor):
                raise ValueError("unsupported HID item")
            value = int.from_bytes(descriptor[index:index + size], "little")
            index += size
            tag = head & 252
            if tag == 0xA4:
                if len(stack) >= 8:
                    raise ValueError("HID stack limit")
                stack.append(state.copy())
            elif tag == 0xB4:
                if not stack:
                    raise ValueError("HID stack underflow")
                state = stack.pop()
            elif tag in (4, 0x14, 0x24, 0x74, 0x84, 0x94):
                if tag == 0x84:
                    if not 1 <= value <= 255:
                        raise ValueError("HID report ID")
                    self.numbered = True
                state[tag] = value
            elif tag in (8, 0x18):
                page = value >> 16 if size == 4 else state.get(4, 0)
                usages.append((page, value & 65535))
            elif tag == 0x28 and usages:
                page, first = usages[-1]
                usages.extend((page, code) for code in range(first + 1, min(value, first + 31) + 1))
            elif not head & 12:
                if tag == 0xA0:
                    if len(collections) >= 16:
                        raise ValueError("HID collection limit")
                    usage = usages[0] if usages else None
                    if usage == (13, 34):
                        finger += 1
                    collections.append((usage, finger))
                elif tag == 0xC0:
                    if not collections:
                        raise ValueError("HID collection underflow")
                    collections.pop()
                elif tag in (0x80, 0xB0):
                    rid = state.get(0x84, 0)
                    width, count = state.get(0x74, 0), state.get(0x94, 0)
                    offsets = self.sizes if tag == 0x80 else features
                    start = offsets.get(rid, 0)
                    if not width or not count or start + count * width > 4096:
                        raise ValueError("HID report length")
                    offsets[rid] = start + count * width
                    if value & 3 == 2 and width <= 32:
                        slot = next((i for usage, i in reversed(collections) if usage == (13, 34)), 0)
                        for i, usage in enumerate(usages[:count]):
                            pos = start + i * width
                            if tag == 0xB0:
                                if (usage == (13, 82) and rid and not pos and width == 8
                                        and collections and collections[0][0] == (13, 14)
                                        and state.get(0x24, 0) >= 3):
                                    modes.append(rid)
                                continue
                            key = USAGES.get(usage)
                            if key:
                                groups = self.fields.setdefault(rid, {})
                                group = 0 if key in ("button", "right", "contacts", "scan") else slot
                                fields = groups.setdefault(group, {})
                                fields.setdefault(key, (pos, width, bool(value & 4), state.get(0x24, 0)))
                usages.clear()
        self.axes = {}
        self.multitouch = False
        for rid, groups in self.fields.items():
            axes = [v for v in groups.values() if "x" in v and "y" in v]
            if not axes or len(axes) > 10:
                continue
            self.axes[rid] = axes
            if "contacts" in groups.get(0, {}) and "tip" in axes[0] and "id" in axes[0]:
                self.multitouch = True
        if not self.axes:
            raise ValueError("no HID pointer axes")
        # Only write a dedicated one-byte Input Mode feature. Never overwrite
        # unrelated configuration fields in a feature shared with other uses.
        if self.multitouch and not screen and len(modes) == 1 and features[modes[0]] == 8:
            self.input_mode = modes[0]

    def decode(self, payload):
        if not payload:
            return
        rid = payload[0] if self.numbered else 0
        axes = self.axes.get(rid)
        data = payload[int(self.numbered):]
        if not axes or len(data) * 8 < self.sizes[rid]:
            return
        bits = int.from_bytes(data, "little")

        def field(group, name, default=0):
            if name not in group:
                return default
            offset, width, relative, _ = group[name]
            v = (bits >> offset) & ((1 << width) - 1)
            return v - (1 << width) if relative and v >> (width - 1) else v

        common = self.fields[rid].get(0, {})
        button = int(bool(field(common, "button"))) | (2 if field(common, "right") else 0)
        first = axes[0]
        if first["x"][2] and first["y"][2]:
            return ("relative", field(first, "x"), field(first, "y"), button)
        if "tip" not in first or first["x"][2] or first["y"][2]:
            return
        # Hybrid reports carry the total in the first packet, then zero in
        # continuation packets. Count slots (including lifts), not active tips.
        count = field(common, "contacts", len(axes))
        if self.screen:
            # Keep the known-working touchscreen as a single primary pointer.
            count = min(count, 1)
        scan = field(common, "scan")
        points, palm = [], False
        if not count and self.pending:
            prev, stamp, count, points, palm = self.pending
            if prev != rid or stamp != scan:
                self.pending = None
                return
        self.pending = None
        if count > 10:
            return
        for axis in axes[:count]:
            if not field(axis, "tip"):
                continue
            if not self.screen and not field(axis, "confidence", 1):
                palm = True
                continue
            coords = []
            for key in ("x", "y"):
                limit = axis[key][3]
                value = field(axis, key)
                if not limit or not 0 <= value <= limit:
                    return
                coords.append(value * 65535 // limit)
            points.append((field(axis, "id", len(points)), *coords))
        if count > len(axes):
            self.pending = rid, scan, count - len(axes), points, palm
            return
        self.max_seen = max(self.max_seen, len(points))
        if not self.screen and ("contacts" in common or len(axes) > 1 or palm):
            return "contacts", tuple(sorted(points)), palm, button
        if not points:
            return ("screen" if self.screen else "pad"), -1, -1, button
        _, x, y = points[0]
        return ("screen" if self.screen else "pad"), x, y, (1 if self.screen else button)
