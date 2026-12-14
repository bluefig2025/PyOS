def u(data, i, n=4):
    if i < 0 or i + n > len(data):
        raise ValueError("truncated record")
    return int.from_bytes(data[i : i + n], "little")


def put(data, i, value, n=4):
    if i < 0 or i + n > len(data) or value < 0 or value >= 1 << (8 * n):
        raise ValueError("field overflow")
    data[i : i + n] = value.to_bytes(n, "little")
