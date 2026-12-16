"""Bounded value messages. No object loading, evaluation or shared references."""

LIMIT = 65536


def pack(obj):
    buf = bytearray()

    def emit(x, depth):
        if depth > 12:
            raise ValueError("message nesting")
        if x is None:
            buf.append(0)
        elif x is False:
            buf.append(1)
        elif x is True:
            buf.append(2)
        else:
            if isinstance(x, int):
                tag, x = 3, str(x).encode()
            elif isinstance(x, str):
                tag, x = 4, x.encode()
            elif isinstance(x, (bytes, bytearray)):
                tag = 5
            elif isinstance(x, tuple):
                tag = 6
            elif isinstance(x, list):
                tag = 7
            elif isinstance(x, dict):
                tag = 8
            else:
                raise TypeError("message value")
            n = len(x)
            if n > (65533 if tag < 6 else 4096):
                raise ValueError("message field size")
            buf.extend(bytes((tag, n >> 8, n & 255)))
            if tag < 6:
                buf.extend(x)
            elif tag == 8:
                for key, value in x.items():
                    emit(key, depth + 1)
                    emit(value, depth + 1)
            else:
                for value in x:
                    emit(value, depth + 1)
        if len(buf) > LIMIT:
            raise ValueError("message size")

    emit(obj, 0)
    return bytes(buf)


def unpack(data):
    pos = count = 0

    def take(depth):
        nonlocal pos, count
        count += 1
        if depth > 12 or count > 8192 or pos >= len(data):
            raise ValueError("message bounds")
        tag = data[pos]
        pos += 1
        if tag <= 2:
            return (None, False, True)[tag]
        if tag > 8 or pos + 2 > len(data):
            raise ValueError("message tag")
        n = data[pos] * 256 + data[pos + 1]
        pos += 2
        if pos + n > len(data):
            raise ValueError("short message")
        if tag < 6:
            raw = data[pos : pos + n]
            pos += n
            if tag == 3:
                if n > 24:
                    raise ValueError("integer size")
                return int(raw)
            return raw.decode() if tag == 4 else raw
        if n > 4096:
            raise ValueError("message length")
        if tag == 8:
            out = {}
            for _ in range(n):
                key = take(depth + 1)
                if type(key) not in (str, int):
                    raise ValueError("key type")
                out[key] = take(depth + 1)
            return out
        values = [take(depth + 1) for _ in range(n)]
        return tuple(values) if tag == 6 else values

    if len(data) > LIMIT:
        raise ValueError("message size")
    result = take(0)
    if pos != len(data):
        raise ValueError("trailing data")
    return result
