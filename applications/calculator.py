"""Constrained decimal expression evaluator, rounded toward zero at 6 places."""

SCALE = 1000000


def calculate(expr):
    if not expr or len(expr) > 48:
        raise ValueError("Enter a shorter expression")
    total = term = 0
    i = 0
    op = "+"
    while i < len(expr):
        sign = 1
        if expr[i] == "-":
            sign = -1
            i += 1
        start = i
        while i < len(expr) and expr[i] in "0123456789.":
            i += 1
        parts = expr[start:i].split(".")
        if len(parts) > 2 or not "".join(parts) or len(parts[-1]) > 6 and len(parts) == 2:
            raise ValueError("Invalid decimal")
        value = int(parts[0] or "0") * SCALE
        if len(parts) == 2:
            value += int((parts[1] + "000000")[:6])
        value *= sign
        if op in "+-":
            total += term
            term = value if op == "+" else -value
        else:
            if op == "/" and not value:
                raise ValueError("Division by zero")
            neg = (term < 0) != (value < 0)
            term = abs(term * value) // SCALE if op == "*" else abs(term) * SCALE // abs(value)
            if neg:
                term = -term
        if i < len(expr):
            op = expr[i]
            i += 1
            if op not in "+-*/" or i == len(expr):
                raise ValueError("Incomplete expression")
    n = total + term
    return ("-" if n < 0 else "") + ("%d.%06d" % (abs(n) // SCALE, abs(n) % SCALE)).rstrip("0").rstrip(
        "."
    )
