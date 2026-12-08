"""Compact date display ("1-5, 7-9, 11, 12") and parsing it back."""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta
from itertools import groupby

_MONTH_LOOKUP = {}
for _i in range(1, 13):
    _MONTH_LOOKUP[calendar.month_abbr[_i].lower()] = _i
    _MONTH_LOOKUP[calendar.month_name[_i].lower()] = _i
_MONTH_LOOKUP["sept"] = 9


def to_date(d) -> date:
    if isinstance(d, date):
        return d
    return date.fromisoformat(str(d)[:10])


def _day_tokens(days: list[int]) -> list[str]:
    """Days in one month -> tokens. Runs of 3+ become ranges; others stay single."""
    tokens, run = [], [days[0]]
    for d in days[1:]:
        if d == run[-1] + 1:
            run.append(d)
            continue
        tokens.extend(_run_tokens(run))
        run = [d]
    tokens.extend(_run_tokens(run))
    return tokens


def _run_tokens(run: list[int]) -> list[str]:
    if len(run) >= 3:
        return ["{}-{}".format(run[0], run[-1])]
    return [str(d) for d in run]


def compact(dates, header: tuple[int, int] | None = None) -> str:
    """
    Format show dates compactly.

    header = (year, month) of the month section the row sits under; dates in
    that month show as bare day numbers, other months get a prefix ("Jan 1-3").
    Defaults to the month of the earliest date.
    """
    ds = sorted({to_date(d) for d in dates})
    if not ds:
        return ""
    if header is None:
        header = (ds[0].year, ds[0].month)

    tokens = []
    for (y, m), grp in groupby(ds, key=lambda d: (d.year, d.month)):
        toks = _day_tokens([d.day for d in grp])
        if (y, m) != header:
            toks[0] = "{} {}".format(calendar.month_abbr[m], toks[0])
        tokens.extend(toks)

    if len(ds) == 2:
        return " & ".join(tokens)
    return ", ".join(tokens)


def _resolve_month(name: str, header_year: int, header_month: int) -> tuple[int, int]:
    m = _MONTH_LOOKUP.get(name.lower().rstrip("."))
    if not m:
        raise ValueError("Unknown month '{}'".format(name))
    year = header_year if m >= header_month else header_year + 1
    return year, m


_TOKEN = re.compile(
    r"(?:(?P<m1>[A-Za-z]+)\.?\s*)?(?P<d1>\d{1,2})"
    r"(?:\s*-\s*(?:(?P<m2>[A-Za-z]+)\.?\s*)?(?P<d2>\d{1,2}))?"
)


def parse(text: str, header: tuple[int, int]) -> list[date]:
    """
    Parse what a person typed in the DATE cell back into dates.
    Accepts things like "1-5, 7 & 9", "28-31, Jan 1-3", "Dec 30 & Jan 2".
    """
    hy, hm = header
    y, m = hy, hm
    out: set[date] = set()
    for raw in re.split(r"\s*(?:,|&|\band\b)\s*", (text or "").strip()):
        tok = raw.strip()
        if not tok:
            continue
        mt = _TOKEN.fullmatch(tok)
        if not mt:
            raise ValueError("Couldn't read '{}'. Use days like 1-5, 7 & 9".format(tok))
        if mt["m1"]:
            y, m = _resolve_month(mt["m1"], hy, hm)
        start = date(y, m, int(mt["d1"]))
        if mt["d2"]:
            if mt["m2"]:
                y, m = _resolve_month(mt["m2"], hy, hm)
            end = date(y, m, int(mt["d2"]))
            if end < start:
                raise ValueError("Range '{}' goes backwards".format(tok))
            d = start
            while d <= end:
                out.add(d)
                d += timedelta(days=1)
        else:
            out.add(start)
    if not out:
        raise ValueError("Enter at least one date")
    return sorted(out)


def length_label(minutes) -> str:
    """112 -> '1:52', 45 -> '0:45', None -> ''."""
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return ""
    return "{}:{:02d}".format(minutes // 60, minutes % 60) if minutes > 0 else ""


def friday_week_ranges(y: int, m: int) -> list[tuple[date, date]]:
    """A-List weeks (Friday to Thursday) touching a month, as (friday, thursday) pairs;
    the first and last weeks spill into the neighbouring months."""
    first = date(y, m, 1)
    last = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    start = first - timedelta(days=(first.weekday() - 4) % 7)  # the Friday on or before the 1st
    out = []
    while start <= last:
        out.append((start, start + timedelta(days=6)))
        start += timedelta(days=7)
    return out


def friday_weeks(y: int, m: int) -> str:
    """e.g. Dec 2026 -> '27-3, 4-10, 11-17, 18-24, 25-31'."""
    return ", ".join("{}-{}".format(a.day, b.day) for a, b in friday_week_ranges(y, m))


def showtime_date(label, today=None):
    """The date in a saved SHOWTIME like 'Tue Dec 8 · 7:20 PM · T18' (the year is the one that
    puts it nearest today). None if it can't be read."""
    m = re.match(r"\s*[A-Za-z]{3}\s+([A-Za-z]{3})\s+(\d{1,2})\b", label or "")
    if not m:
        return None
    mon = _MONTH_LOOKUP.get(m.group(1).lower())
    if not mon:
        return None
    today = today or date.today()
    best = None
    for y in (today.year - 1, today.year, today.year + 1):
        try:
            d = date(y, mon, int(m.group(2)))
        except ValueError:
            continue
        if best is None or abs((d - today).days) < abs((best - today).days):
            best = d
    return best


_SKIP = {"the", "a", "an"}


def split_title(title):
    """('Spider-Man', 'Brand New Day') for 'Spider-Man: Brand New Day'. The first part is the
    first two words, not counting the/a/an; hyphenated words count each piece; a colon ends it."""
    head, rest = (title.split(":", 1) + [""])[:2] if ":" in title else (title, "")
    words, taken, count = head.split(), [], 0
    for i, w in enumerate(words):
        if count >= 2:
            rest = " ".join(words[i:] + ([rest.strip()] if rest.strip() else []))
            break
        taken.append(w)
        if w.lower() not in _SKIP:
            count += len([p for p in w.split("-") if p])
    else:
        rest = rest.strip()
    return " ".join(taken), rest.strip()


def copy_line(title, theater_full, time_text, runtime=None, aud=None, premium=None):
    """'Spider-Man [T12] (2h32m) Brand New Day at AMC River East 21 8:30pm-11:27pm'.
    premium ('IMAX'/'DOLBY') replaces the theater number. The range ends at start + length + 25 min."""
    from datetime import datetime as _dt
    first, rest = split_title(title)
    tag = "[{}]".format(premium) if premium else ("[T{}]".format(aud) if aud is not None else "")
    length = ""
    if runtime:
        length = "({}h{:02d}m)".format(int(runtime) // 60, int(runtime) % 60)
    try:
        start = _dt.strptime(time_text.strip(), "%I:%M %p")
        fmt = lambda t: t.strftime("%-I:%M%p").lower()
        when = fmt(start)
        if runtime:
            when += "-" + fmt(start + timedelta(minutes=int(runtime) + 25))
    except ValueError:
        when = time_text
    parts = [first, tag, length, rest, "at", theater_full, when]
    return " ".join(p for p in parts if p)


def month_label(y: int, m: int) -> str:
    return "{} {}".format(calendar.month_name[m], y)
