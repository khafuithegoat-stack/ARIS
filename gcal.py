"""ARIS calendar: reads Google Calendar through its private read-only link (the "secret address in iCal format").

No Google Cloud project. The link can only read, so ARIS can't change the calendar. To add something it makes a
filled-in Google Calendar page, and the owner presses Save there.

Stdlib only, including repeating events and time zones (Python on Windows has no time zone data of its own, so the
rules that come inside the calendar file are used).
"""
import re
import urllib.error
import urllib.request
from calendar import monthrange
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlencode, urlsplit

DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
WHEN = ("today", "tomorrow", "this week", "this weekend", "next week", "next 30 days", "next 12 months", "past 30 days", "date")
SETTINGS = "https://calendar.google.com/calendar/u/0/r/settings"


def check_link(url):
    url = re.sub(r"^webcal://", "https://", str(url).strip())
    u = urlsplit(url)
    if u.scheme != "https" or u.hostname != "calendar.google.com" or not u.path.startswith("/calendar/ical/") or not u.path.endswith(".ics"):
        raise ValueError("that isn't the right link. It starts with https://calendar.google.com/calendar/ical/ and ends with .ics "
                         "(in Google Calendar: Settings, your calendar, \"Secret address in iCal format\")")
    return url


def download(url, limit=25_000_000):
    """The errors never contain the link, because the link is the key."""
    import webpage
    try:
        with webpage.opener().open(urllib.request.Request(check_link(url), headers={"User-Agent": "ARIS/1.0"}), timeout=40) as r:
            raw = r.read(limit).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise RuntimeError("Google doesn't accept that calendar link any more. Copy the secret address again." if e.code in (401, 403, 404)
                           else f"Google Calendar answered with error {e.code}")
    except (OSError, ValueError) as e:
        raise RuntimeError(f"couldn't reach Google Calendar ({type(e).__name__})")
    if "BEGIN:VCALENDAR" not in raw[:200]:
        raise RuntimeError("that link didn't return a calendar")
    return raw


# --------------------------------------------------------------- the .ics format
def blocks(text):
    """[(kind, [(name, params, value)])] for each event and time zone rule, plus the calendar's own lines."""
    top, stack, out = [], [], []
    for line in re.sub(r"\r?\n[ \t]", "", text).splitlines():
        m = re.match(r'([A-Za-z0-9-]+)((?:;[^=:;]+=(?:"[^"]*"|[^:;]*))*):(.*)$', line)
        if not m:
            continue
        name, value = m[1].upper(), m[3]
        params = {k.upper(): v.strip('"') for k, v in re.findall(r';([^=]+)=("[^"]*"|[^;]*)', m[2])}
        if name == "BEGIN":
            stack.append((value.upper(), []))
            if value.upper() in ("VEVENT", "VTIMEZONE", "STANDARD", "DAYLIGHT"):
                out.append((stack[-1][0], stack[-1][1], out[-1][1] if value.upper() in ("STANDARD", "DAYLIGHT") and out else None))
        elif name == "END":
            if stack:
                stack.pop()
        elif stack:
            stack[-1][1].append((name, params, value))
            if len(stack) == 1:
                top.append((name, params, value))
    return top, out


def plain(v):
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m[1] in "nN" else m[1], v)


def rule_dates(start, rule):
    """The dates of a repeating event, in order, from its RRULE. start: naive datetime or date."""
    r = dict(x.split("=", 1) for x in rule.upper().split(";") if "=" in x)
    freq, step = r.get("FREQ"), max(1, int(r.get("INTERVAL", 1)))
    if freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY") or any(k in r for k in ("BYWEEKNO", "BYYEARDAY", "BYHOUR", "BYMINUTE")):
        yield start  # a rare kind of rule: at least the first one is right
        return
    day0 = start.date() if isinstance(start, datetime) else start
    byday = [(int(n) if n else 0, DAYS.index(d)) for n, d in re.findall(r"([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)", r.get("BYDAY", ""))]
    months = [int(x) for x in r["BYMONTH"].split(",")] if "BYMONTH" in r else []
    mdays = [int(x) for x in r["BYMONTHDAY"].split(",")] if "BYMONTHDAY" in r else []
    pos = [int(x) for x in r["BYSETPOS"].split(",")] if "BYSETPOS" in r else []
    count = int(r["COUNT"]) if "COUNT" in r else None

    def in_month(y, m):
        last = monthrange(y, m)[1]
        if byday:
            got = []
            for n, wd in byday:
                ds = [d for d in range(1, last + 1) if date(y, m, d).weekday() == wd]
                got += ds if not n else ds[n - 1:n] if n > 0 else ds[n:][:1]
            got = sorted(set(got) & {d if d > 0 else last + 1 + d for d in mdays} if mdays else set(got))
        else:
            got = sorted({d if d > 0 else last + 1 + d for d in mdays or [day0.day]})
        return [date(y, m, d) for d in got if 1 <= d <= last]
    made, i = 0, 0
    while i < 20000:
        if freq == "DAILY":
            d = day0 + timedelta(days=i * step)
            group = [d] if (not byday or d.weekday() in [w for _, w in byday]) and (not months or d.month in months) and (not mdays or d.day in mdays) else []
        elif freq == "WEEKLY":
            wkst = DAYS.index(r.get("WKST", "MO"))
            week = day0 - timedelta(days=(day0.weekday() - wkst) % 7) + timedelta(weeks=i * step)
            group = sorted(week + timedelta(days=(w - wkst) % 7) for w in ({w for _, w in byday} or {day0.weekday()}))
            group = [d for d in group if not months or d.month in months]
        elif freq == "MONTHLY":
            y, m = divmod(day0.year * 12 + day0.month - 1 + i * step, 12)
            group = in_month(y, m + 1) if not months or m + 1 in months else []
        else:
            y = day0.year + i * step
            group = [d for m in (sorted(months) or [day0.month]) for d in in_month(y, m)] if y < 9999 else []
        if pos:
            group = sorted({group[p - 1 if p > 0 else p] for p in pos if -len(group) <= p <= len(group) and p})
        for d in group:
            if d < day0:
                continue
            if count is not None and made >= count:
                return
            made += 1
            yield datetime.combine(d, start.time()) if isinstance(start, datetime) else d
        i += 1
        if day0.year + (i * step if freq == "YEARLY" else i * step // 12 if freq == "MONTHLY" else i * step // 52 if freq == "WEEKLY" else i * step // 365) > 2200:
            return


class Zones:
    """Time zones as described inside the calendar file."""

    def __init__(self, found):
        self.z = {}
        for kind, lines, parent in found:
            if kind in ("STANDARD", "DAYLIGHT") and parent is not None:
                tz = next((v for n, _, v in self._zone(found, parent) if n == "TZID"), None)
                d = {n: v for n, _, v in lines}
                if tz and "DTSTART" in d and "TZOFFSETTO" in d:
                    self.z.setdefault(tz, []).append((datetime.strptime(d["DTSTART"][:15], "%Y%m%dT%H%M%S"), d.get("RRULE"), self._off(d["TZOFFSETTO"])))
        self.memo = {}

    @staticmethod
    def _zone(found, parent):
        for kind, lines, _ in reversed(found[: next(i for i, f in enumerate(found) if f[1] is parent) + 1]):
            if kind == "VTIMEZONE":
                return lines
        return []

    @staticmethod
    def _off(s):
        m = re.match(r"([+-])(\d\d)(\d\d)", s)
        return timedelta(hours=int(m[2]), minutes=int(m[3])) * (-1 if m[1] == "-" else 1)

    def aware(self, dt, tz):
        rules = self.z.get(tz)
        if not rules:
            return dt.replace(tzinfo=timezone.utc) if tz in ("UTC", "GMT", "Etc/UTC") else dt.astimezone()  # unknown zone: this laptop's
        if (tz, dt.year) not in self.memo:
            jumps = []
            for start, rule, off in rules:
                if not rule:
                    jumps.append((start, off))
                    continue
                for d in rule_dates(start, re.sub(r";?UNTIL=[^;]*", "", rule)):
                    if d.year > dt.year:
                        break
                    if d.year >= dt.year - 1:
                        jumps.append((d, off))
            self.memo[tz, dt.year] = sorted(jumps, key=lambda j: j[0])
        off = rules[0][2]
        for at, o in self.memo[tz, dt.year]:
            if at <= dt:
                off = o
        return dt.replace(tzinfo=timezone(off))


def parse_time(params, value, zones):
    """date (all day) or aware datetime, plus the naive start and zone needed for repeats."""
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", value):
        d = datetime.strptime(value[:8], "%Y%m%d").date()
        return d, d, None
    n = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
    tz = "UTC" if value.endswith("Z") else params.get("TZID", "")
    return zones.aware(n, tz), n, tz


def midnight(d):
    return datetime.combine(d, time()).astimezone()


def events(text, start, end):
    """Everything between two aware datetimes: [{"title", "start", "end", "all_day", "place", "notes"}], in order."""
    top, found = blocks(text)
    zones, out, moved, masters = Zones(found), [], set(), []
    for kind, lines, _ in found:
        if kind != "VEVENT":
            continue
        e = {}
        for n, p, v in lines:
            e.setdefault(n, []).append((p, v))
        if "DTSTART" not in e:
            continue
        uid = e.get("UID", [({}, "")])[0][1]
        if "RECURRENCE-ID" in e:  # one changed or cancelled date of a repeating event
            moved.add((uid, parse_time(*e["RECURRENCE-ID"][0], zones)[0]))
        masters.append((uid, e))
    for uid, e in masters:
        try:
            if e.get("STATUS", [({}, "")])[0][1].upper() == "CANCELLED":
                continue
            first, naive, tz = parse_time(*e["DTSTART"][0], zones)
            all_day = not isinstance(first, datetime)
            if "DTEND" in e:
                length = parse_time(*e["DTEND"][0], zones)[0] - first
            elif "DURATION" in e:
                m = re.match(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", e["DURATION"][0][1])
                w, d, h, mi, s = (int(x or 0) for x in m.groups())
                length = timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)
            else:
                length = timedelta(days=1) if all_day else timedelta()
            skip = {parse_time(p, v, zones)[0] for p, vs in e.get("EXDATE", []) for v in vs.split(",")}
            rule = e.get("RRULE", [({}, "")])[0][1] if "RECURRENCE-ID" not in e else ""
            until = re.search(r"UNTIL=(\d{8}(?:T\d{6}Z?)?)", rule)
            until = parse_time({"TZID": tz or ""}, until[1], zones)[0] if until else None
            for n in rule_dates(naive, rule) if rule else [naive]:
                at = n if all_day else zones.aware(n, tz)
                begins = midnight(at) if all_day else at
                if begins >= end:
                    break
                if until is not None:
                    a, b = (at if all_day else at.date() if not isinstance(until, datetime) else at), until
                    if all_day and isinstance(b, datetime):
                        b = b.date()
                    if a > b:
                        break
                finishes = midnight(at + length) if all_day else at + length
                if (finishes <= start and begins < start) or at in skip or ("RECURRENCE-ID" not in e and (uid, at) in moved):
                    continue
                get = lambda k: plain(e[k][0][1]).strip() if k in e else ""
                out.append({"title": get("SUMMARY") or "(no title)", "start": begins, "end": finishes, "all_day": all_day, "place": get("LOCATION"), "notes": get("DESCRIPTION")})
        except (ValueError, KeyError, OverflowError, AttributeError):
            continue  # one odd event shouldn't hide the rest
    return sorted(out, key=lambda x: (x["start"], x["title"]))


def calendar_name(text):
    return next((plain(v) for n, _, v in blocks(text)[0] if n == "X-WR-CALNAME"), "Calendar")


# --------------------------------------------------------------- questions
def window(when, day="", today=None):
    """(start, end) for one of WHEN."""
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    if when == "date":
        try:
            d = date.fromisoformat(str(day))
        except ValueError:
            raise ValueError("give the date like 2026-12-31")
        a, b = d, d + timedelta(days=1)
    else:
        a, b = {"today": (today, today + timedelta(days=1)), "tomorrow": (today + timedelta(days=1), today + timedelta(days=2)),
                "this week": (today, monday + timedelta(days=7)), "this weekend": (max(today, monday + timedelta(days=5)), monday + timedelta(days=7)),
                "next week": (monday + timedelta(days=7), monday + timedelta(days=14)), "next 30 days": (today, today + timedelta(days=30)),
                "next 12 months": (today, today + timedelta(days=365)), "past 30 days": (today - timedelta(days=30), today)}.get(when, (today, today + timedelta(days=7)))
    return midnight(a), midnight(b)


MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def period(text, today=None):
    """(when, date) the owner means, worked out from their words, because small models get dates wrong."""
    t, today = str(text).lower(), today or date.today()
    m = re.search(r"\b(\d{4}-\d\d-\d\d)\b", t)
    if m:
        return "date", m[1]
    mon = "(" + "|".join(MONTHS) + r")[a-z]*"
    m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? {mon}\b", t)
    d, name = (int(m[1]), m[2]) if m else (0, "")
    if not m:
        m = re.search(rf"\b{mon} (\d{{1,2}})(?:st|nd|rd|th)?\b", t)
        d, name = (int(m[2]), m[1]) if m else (0, "")
    if d:
        for y in (today.year, today.year + 1, today.year + 2, today.year + 3, today.year + 4):
            try:
                day = date(y, MONTHS.index(name) + 1, d)
            except ValueError:
                continue
            if day >= today:
                return "date", day.isoformat()
    for words, when in (("tomorrow", "tomorrow"), ("next week", "next week"), ("weekend", "this weekend"), ("this week", "this week")):
        if words in t:
            return when, ""
    m = re.search(r"\b(mon|tues|wednes|thurs|fri|satur|sun)day\b", t)
    if m:
        ahead = (("mon", "tues", "wednes", "thurs", "fri", "satur", "sun").index(m[1]) - today.weekday()) % 7
        return "date", (today + timedelta(days=ahead)).isoformat()
    if re.search(r"\b(today|tonight|this (morning|afternoon|evening))\b", t):
        return "today", ""
    return "next 30 days", ""


def line(e):
    s, f = e["start"].astimezone(), e["end"].astimezone()
    if e["all_day"]:
        last = f - timedelta(days=1)
        t = f"{s:%a %d %b %Y}, all day" + (f" until {last:%a %d %b}" if last.date() > s.date() else "")
    else:
        t = f"{s:%a %d %b %Y}, {s:%H:%M}" + (f" to {f:%H:%M}" if f > s else "") + (f" ({f:%a %d %b})" if f.date() > s.date() else "")
    return t + f" | {e['title'][:100]}" + (f" | at {e['place'][:80]}" if e["place"] else "")


def look(texts, when="", day="", find="", today=None):
    """{"range", "found", "events": [text]}. find: only events with one of those words."""
    a, b = window(when, day, today)
    got = sorted((e for t in texts for e in events(t, a, b)), key=lambda e: e["start"])
    words = [w for w in re.findall(r"\w{3,}", str(find).lower())]
    if words:
        got = [e for e in got if any(w in f"{e['title']} {e['place']} {e['notes']}".lower() for w in words)]
    return {"range": f"{a:%a %d %b %Y} to {b - timedelta(days=1):%a %d %b %Y}", "found": len(got), "events": [line(e) for e in got[:40]]}


def event_page(title, day, at="", minutes=60, place=""):
    """A Google Calendar page with the event filled in. Nothing is added until the owner presses Save there."""
    title = re.sub(r"\s+", " ", str(title)).strip()
    if not title:
        raise ValueError("give the event a title")
    try:
        d = date.fromisoformat(str(day))
        t = time.fromisoformat(str(at)) if str(at).strip() else None
    except ValueError:
        raise ValueError("give the date like 2026-12-31 and the time like 18:00")
    if t:
        s = datetime.combine(d, t).astimezone().astimezone(timezone.utc)
        dates = f"{s:%Y%m%dT%H%M%SZ}/{s + timedelta(minutes=max(5, min(int(minutes or 60), 1440))):%Y%m%dT%H%M%SZ}"
    else:
        dates = f"{d:%Y%m%d}/{d + timedelta(days=1):%Y%m%d}"
    q = {"action": "TEMPLATE", "text": title[:200], "dates": dates}
    if place:
        q["location"] = str(place)[:200]
    return {"url": "https://calendar.google.com/calendar/render?" + urlencode(q), "title": title, "when": f"{d:%a %d %b %Y}" + (f" at {t:%H:%M}" if t else ", all day")}
