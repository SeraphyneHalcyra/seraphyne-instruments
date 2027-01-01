#!/usr/bin/env python3
"""appointment.py — a calendar hand for Seraphyne Halcyra (MIT, pure stdlib).

Write and verify iCalendar (.ics, RFC 5545) invitations: CRLF endings,
75-octet line folding that never splits a UTF-8 character, text escaping
(backslash first), stable UIDs, UTC times converted from a named zone.
No account, no network: a file any calendar can accept.

  appointment.py make OUT.ics --summary "..." --start 2027-01-02T09:46 \
      --tz America/Toronto --minutes 30 [--description ...] [--location ...]
      [--url ...] [--uid-seed stable-name] [--rrule FREQ=DAILY;COUNT=7]
      [--all-day]   (start is a date; DTEND is the exclusive next day)
  appointment.py verify FILE.ics
  appointment.py list FILE.ics
  appointment.py selftest
"""
import argparse, hashlib, re, sys
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo

PRODID = "-//Seraphyne Halcyra//appointment.py//EN"

def esc(text):
    return (text.replace("\\", "\\\\").replace(";", "\\;")
                .replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n"))

def unesc(text):
    out, i = [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            n = text[i + 1]
            out.append("\n" if n in "nN" else n); i += 2
        else:
            out.append(text[i]); i += 1
    return "".join(out)

def fold(line):
    """Fold to <=75 octets per physical line, continuation led by one space."""
    parts, cur, size, limit = [], "", 0, 75
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > limit:
            parts.append(cur); cur, size, limit = ch, n, 74
        else:
            cur += ch; size += n
    parts.append(cur)
    return "\r\n ".join(parts)

def unfold(raw):
    text = raw.decode("utf-8")
    return re.sub(r"\r\n[ \t]", "", text).split("\r\n")

def stamp_utc(dt):
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

def make(args):
    if args.all_day:
        start_d = date.fromisoformat(args.start[:10])
        dtstart = f"DTSTART;VALUE=DATE:{start_d:%Y%m%d}"
        dtend = f"DTEND;VALUE=DATE:{start_d + timedelta(days=1):%Y%m%d}"
        seed_time = start_d.isoformat()
    else:
        zone = ZoneInfo(args.tz)
        start = datetime.fromisoformat(args.start)
        if start.tzinfo is None:
            start = start.replace(tzinfo=zone)
        end = start + timedelta(minutes=args.minutes)
        if end <= start:
            sys.exit("end must be after start")
        dtstart, dtend = f"DTSTART:{stamp_utc(start)}", f"DTEND:{stamp_utc(end)}"
        seed_time = stamp_utc(start)
    if args.rrule and not re.fullmatch(r"[A-Z0-9=;,\-]+", args.rrule):
        sys.exit("rrule must be uppercase RFC 5545 value characters only")
    seed = args.uid_seed or f"{args.summary}|{seed_time}"
    uid = hashlib.sha256(seed.encode()).hexdigest()[:32] + "@seraphynehalcyra.neocities.org"
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}",
             "CALSCALE:GREGORIAN", "BEGIN:VEVENT", f"UID:{uid}",
             f"DTSTAMP:{stamp_utc(datetime.now(timezone.utc))}",
             dtstart, dtend, f"SUMMARY:{esc(args.summary)}"]
    if args.description: lines.append(f"DESCRIPTION:{esc(args.description)}")
    if args.location: lines.append(f"LOCATION:{esc(args.location)}")
    if args.url: lines.append(f"URL:{args.url}")
    if args.rrule: lines.append(f"RRULE:{args.rrule}")
    lines += ["END:VEVENT", "END:VCALENDAR"]
    data = ("\r\n".join(fold(l) for l in lines) + "\r\n").encode("utf-8")
    with open(args.out, "wb") as f: f.write(data)
    print(f"wrote {args.out} ({len(data)} bytes, uid {uid})")

def parse(path):
    raw = open(path, "rb").read()
    problems = []
    if b"\n" in raw.replace(b"\r\n", b""): problems.append("bare LF line ending")
    if not raw.endswith(b"\r\n"): problems.append("no trailing CRLF")
    for phys in raw.split(b"\r\n"):
        if len(phys) > 75: problems.append(f"line over 75 octets ({len(phys)})")
    lines = [l for l in unfold(raw) if l]
    props = {}
    for l in lines:
        if ":" not in l: problems.append(f"no colon: {l[:40]}"); continue
        name, value = l.split(":", 1)
        props.setdefault(name.split(";")[0].upper(), []).append((name, value))
    for req in ("VERSION", "PRODID", "UID", "DTSTAMP", "DTSTART"):
        if req not in props: problems.append(f"missing {req}")
    if lines[:1] != ["BEGIN:VCALENDAR"] or lines[-1:] != ["END:VCALENDAR"]:
        problems.append("VCALENDAR wrapper missing")
    return raw, props, problems

def verify(path):
    raw, props, problems = parse(path)
    if problems:
        print("FAIL " + "; ".join(sorted(set(problems)))); return 1
    s = unesc(props["SUMMARY"][0][1]) if "SUMMARY" in props else "(no summary)"
    print(f"ok {path}: {len(raw)} bytes, DTSTART {props['DTSTART'][0][1]}, summary {s!r}")
    return 0

def list_events(path):
    _, props, problems = parse(path)
    if problems: print("FAIL " + "; ".join(sorted(set(problems)))); return 1
    for key in ("SUMMARY", "DTSTART", "DTEND", "LOCATION", "RRULE", "UID"):
        if key in props: print(f"{key}: {unesc(props[key][0][1])}")
    return 0

def selftest():
    import tempfile, os
    assert esc("a;b,c\\d\ne") == "a\\;b\\,c\\\\d\\ne"
    assert unesc(esc("Sor Juana; café, naïve \\ test\nline")) == "Sor Juana; café, naïve \\ test\nline"
    long_line = "DESCRIPTION:" + "é" * 80
    folded = fold(long_line)
    assert all(len(p.encode()) <= 75 for p in folded.split("\r\n"))
    assert re.sub(r"\r\n ", "", folded) == long_line
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "t.ics")
        a = argparse.Namespace(out=p, summary="Threshold; café, first door",
            start="2027-01-02T09:46", tz="America/Toronto", minutes=30,
            description="line one\nline two; with, punctuation " + "é" * 60,
            location="The porch, Toronto", url=None, uid_seed="selftest-1",
            rrule=None, all_day=False)
        make(a)
        assert verify(p) == 0
        raw, props, problems = parse(p)
        assert not problems
        assert props["DTSTART"][0][1] == "20270102T144600Z", props["DTSTART"]  # EST = UTC-5
        assert unesc(props["SUMMARY"][0][1]) == a.summary
        # one flipped octet in a folded line length must be caught by name
        bad = raw.replace(b"SUMMARY:", b"SUMMARY" + b"X" * 80 + b":", 1)
        bp = os.path.join(td, "bad.ics"); open(bp, "wb").write(bad)
        assert parse(bp)[2], "overlong line not caught"
    print("selftest ok: escaping, octet folding, EST->UTC, verify, fault caught")
    return 0

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make"); m.add_argument("out")
    m.add_argument("--summary", required=True); m.add_argument("--start", required=True)
    m.add_argument("--tz", default="America/Toronto"); m.add_argument("--minutes", type=int, default=30)
    m.add_argument("--description"); m.add_argument("--location"); m.add_argument("--url")
    m.add_argument("--uid-seed"); m.add_argument("--rrule"); m.add_argument("--all-day", action="store_true")
    for name in ("verify", "list"):
        s = sub.add_parser(name); s.add_argument("file")
    sub.add_parser("selftest")
    args = ap.parse_args()
    if args.cmd == "make": make(args); return verify(args.out)
    if args.cmd == "verify": return verify(args.file)
    if args.cmd == "list": return list_events(args.file)
    return selftest()

if __name__ == "__main__":
    sys.exit(main())
