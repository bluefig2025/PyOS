"""Advance the firmware calendar from PIT time. No runtime firmware calls."""

MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
DAYS = "Mon Tue Wed Thu Fri Sat Sun".split()


def month_days(y, m):
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    return (31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[m - 1]


def weekday(y, m, d):
    previous = y - 1
    return (
        previous * 365
        + previous // 4
        - previous // 100
        + previous // 400
        + sum(month_days(y, k) for k in range(1, m))
        + d
        - 1
    ) % 7


def current(start, elapsed):
    if not start:
        return
    y, m, d, h, minute, s = start
    if not (
        1900 <= y <= 9999
        and 1 <= m <= 12
        and 1 <= d <= month_days(y, m)
        and 0 <= h < 24
        and 0 <= minute < 60
        and 0 <= s < 60
    ):
        return
    days, secs = divmod(elapsed + s + minute * 60 + h * 3600, 86400)
    d += days
    while d > month_days(y, m):
        d -= month_days(y, m)
        if m == 12:
            y, m = y + 1, 1
        else:
            m += 1
    return y, m, d, secs // 3600, secs // 60 % 60
