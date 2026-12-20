"""Offline capacity analysis. Times are UTC epoch seconds, sizes are bytes."""
import math
import os
import sqlite3
from dataclasses import dataclass
from statistics import median
from contextlib import closing

HOUR = 3600
DAY = 24 * HOUR


@dataclass(frozen=True)
class Point:
    ts: int
    total: int
    used: int
    available: int

    def __post_init__(self):
        if self.ts < 0 or self.total <= 0 or min(self.used, self.available) < 0:
            raise ValueError("Invalid timestamp or size")
        if self.used + self.available > self.total:
            raise ValueError("Used plus available exceeds total")

    @property
    def percent(self):
        return 100 * self.used / self.total


def measure(path, now):
    s = os.statvfs(path)
    return Point(now, s.f_blocks * s.f_frsize,
                 (s.f_blocks - s.f_bfree) * s.f_frsize,
                 max(0, s.f_bavail) * s.f_frsize)


def history(db, name, point=None):
    with closing(sqlite3.connect(db, timeout=10)) as conn, conn:
        if point is not None:
            conn.execute("""CREATE TABLE IF NOT EXISTS samples
                (name TEXT, ts INTEGER, total INTEGER, used INTEGER,
                 available INTEGER, PRIMARY KEY(name, ts))""")
            conn.execute("INSERT OR REPLACE INTO samples VALUES(?,?,?,?,?)",
                         (name, point.ts, point.total, point.used, point.available))
            conn.execute("DELETE FROM samples WHERE name=? AND ts<?",
                         (name, point.ts - 30 * DAY))
        rows = conn.execute("""SELECT ts,total,used,available FROM samples
                             WHERE name=? ORDER BY ts""", (name,))
        return [Point(*row) for row in rows]


def fit(points):
    """Theil–Sen regression of available bytes on elapsed hours."""
    origin = points[0].ts
    x = [(p.ts - origin) / HOUR for p in points]
    y = [p.available for p in points]
    slope = median((y[j] - y[i]) / (x[j] - x[i])
                   for j in range(len(x)) for i in range(j))
    intercept = median(v - slope * t for t, v in zip(x, y))
    return slope, intercept


@dataclass(frozen=True)
class Forecast:
    state: str
    rate: float | None = None
    hours: float | None = None
    mae: float | None = None
    count: int = 0


def predict(points, now, stale=1800):
    if not points:
        return Forecast("empty")
    if any(a.ts >= b.ts for a, b in zip(points, points[1:])):
        raise ValueError("Timestamps must increase")
    last = points[-1]
    if last.ts > now or now - last.ts > stale:
        return Forecast("stale")
    if last.available == 0:
        return Forecast("full", hours=0)
    # Reset at resize, long collection gap or a large change in reserved space.
    start = 0
    for i, (a, b) in enumerate(zip(points, points[1:]), 1):
        if (a.total != b.total or b.ts - a.ts > 6 * HOUR or
                abs(a.used + a.available - b.used - b.available) > .01 * b.total):
            start = i
    window = [p for p in points[start:] if last.ts - p.ts <= 7 * DAY]
    if len(window) < 12 or last.ts - window[0].ts < 6 * HOUR:
        return Forecast("learning", count=len(window))
    # Bound quadratic pair generation while retaining both ends.
    n = min(168, len(window))
    data = [window[round(i * (len(window) - 1) / (n - 1))] for i in range(n)]
    split = int(n * .8)
    m, c = fit(data[:split])
    errors = [abs(p.available - (c + m * (p.ts - data[0].ts) / HOUR))
              for p in data[split:]]
    mae = sum(errors) / len(errors)
    rate = -fit(data)[0]
    if mae > .05 * last.total:
        return Forecast("unstable", rate, None, mae, n)
    if rate <= 0:
        return Forecast("steady", rate, None, mae, n)
    eta = last.available / rate
    return Forecast("growing" if eta <= 720 else "beyond horizon",
                    rate, eta if eta <= 720 else None, mae, n)


def demo(now):
    gib = 1024**3
    return [Point(now - (72-i)*HOUR, 100*gib, used, 98*gib-used)
            for i in range(73)
            for used in [round((56 + .38*i + .45*math.sin(i/3))*gib)]]
