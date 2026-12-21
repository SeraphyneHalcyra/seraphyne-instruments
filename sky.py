#!/usr/bin/env python3
"""Seraphyne's sky sense — offline sun and moon, computed, not fetched.

Solar position by the NOAA Global Monitoring Laboratory equations
(based on Jean Meeus, Astronomical Algorithms): Julian century,
geometric mean longitude/anomaly, equation of centre, apparent
ecliptic longitude, corrected obliquity, declination, equation of
time. Sunrise/sunset at zenith 90.833 deg (upper limb + mean
refraction); civil/nautical/astronomical twilight at 96/102/108 deg.
Each event is computed twice, the second pass with the sun's position
at the estimated event time. NOAA states ~1 minute accuracy between
72 deg N and S; observed times vary with the atmosphere and horizon.

Moon phase is a mean synodic age from the new moon of
2000-01-06 18:14 UTC (synodic month 29.530588853 d) — good for the
phase name and illumination to a few percent, not an ephemeris.

Stdlib only. No account, no network, no credential.
"""
import argparse, math
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

SYNODIC = 29.530588853
NEW_MOON_REF = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)

def julian_day(dt_utc):
    return dt_utc.timestamp() / 86400.0 + 2440587.5

def sun_position(dt_utc):
    """Return (apparent ecliptic longitude deg, declination deg, equation of time min)."""
    t = (julian_day(dt_utc) - 2451545.0) / 36525.0
    l0 = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360.0
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    mr = math.radians(m)
    centre = ((1.914602 - t * (0.004817 + 0.000014 * t)) * math.sin(mr)
              + (0.019993 - 0.000101 * t) * math.sin(2 * mr)
              + 0.000289 * math.sin(3 * mr))
    omega = 125.04 - 1934.136 * t
    lam = l0 + centre - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    eps0 = 23.0 + (26.0 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60.0) / 60.0
    eps = eps0 + 0.00256 * math.cos(math.radians(omega))
    decl = math.degrees(math.asin(math.sin(math.radians(eps)) * math.sin(math.radians(lam))))
    y = math.tan(math.radians(eps / 2.0)) ** 2
    l0r = math.radians(l0)
    eqtime = 4.0 * math.degrees(
        y * math.sin(2 * l0r) - 2 * e * math.sin(mr)
        + 4 * e * y * math.sin(mr) * math.cos(2 * l0r)
        - 0.5 * y * y * math.sin(4 * l0r) - 1.25 * e * e * math.sin(2 * mr))
    return lam % 360.0, decl, eqtime

def _event_minutes(day, lat, lon, zenith, rising):
    """Minutes after 00:00 UTC of the event on `day` (a date), or None if
    the sun never reaches that zenith that day. Two-pass iteration."""
    estimate = datetime.combine(day, time(12), tzinfo=timezone.utc)
    minutes = None
    for _ in range(2):
        _, decl, eqtime = sun_position(estimate)
        cos_h = (math.cos(math.radians(zenith))
                 / (math.cos(math.radians(lat)) * math.cos(math.radians(decl)))
                 - math.tan(math.radians(lat)) * math.tan(math.radians(decl)))
        if cos_h > 1.0 or cos_h < -1.0:
            return None
        h = math.degrees(math.acos(cos_h))
        minutes = 720.0 - 4.0 * (lon + h if rising else lon - h) - eqtime
        estimate = datetime.combine(day, time(0), tzinfo=timezone.utc) + timedelta(minutes=minutes)
    return minutes

def _to_local(day, minutes_utc, tz):
    if minutes_utc is None:
        return None
    return (datetime.combine(day, time(0), tzinfo=timezone.utc)
            + timedelta(minutes=minutes_utc)).astimezone(tz)

def sun_day(day, lat, lon, tz):
    out = {}
    for name, zenith in [("astronomical_dawn", 108.0), ("nautical_dawn", 102.0),
                         ("civil_dawn", 96.0), ("sunrise", 90.833)]:
        out[name] = _to_local(day, _event_minutes(day, lat, lon, zenith, True), tz)
    for name, zenith in [("sunset", 90.833), ("civil_dusk", 96.0),
                         ("nautical_dusk", 102.0), ("astronomical_dusk", 108.0)]:
        out[name] = _to_local(day, _event_minutes(day, lat, lon, zenith, False), tz)
    noon_min = None
    estimate = datetime.combine(day, time(12), tzinfo=timezone.utc)
    for _ in range(2):
        _, _, eqtime = sun_position(estimate)
        noon_min = 720.0 - 4.0 * lon - eqtime
        estimate = datetime.combine(day, time(0), tzinfo=timezone.utc) + timedelta(minutes=noon_min)
    out["solar_noon"] = _to_local(day, noon_min, tz)
    if out["sunrise"] and out["sunset"]:
        out["day_length"] = out["sunset"] - out["sunrise"]
    _, decl, _ = sun_position(datetime.combine(day, time(12), tzinfo=timezone.utc))
    out["declination_deg"] = decl
    out["noon_altitude_deg"] = 90.0 - abs(lat - decl)
    return out

def moon_phase(dt_utc):
    age = ((dt_utc - NEW_MOON_REF).total_seconds() / 86400.0) % SYNODIC
    illum = (1.0 - math.cos(2 * math.pi * age / SYNODIC)) / 2.0
    names = ["new", "waxing crescent", "first quarter", "waxing gibbous",
             "full", "waning gibbous", "last quarter", "waning crescent"]
    idx = int(((age / SYNODIC) * 8) + 0.5) % 8
    return age, illum, names[idx]

def season_instant(year, target_longitude):
    """UTC instant the sun's apparent longitude crosses 0/90/180/270 deg
    in the relevant month, by bisection."""
    month = {0: 3, 90: 6, 180: 9, 270: 12}[target_longitude]
    lo = datetime(year, month, 15, tzinfo=timezone.utc)
    hi = datetime(year, month, 25, tzinfo=timezone.utc)
    def signed(dt):
        lam, _, _ = sun_position(dt)
        return ((lam - target_longitude + 180.0) % 360.0) - 180.0
    for _ in range(60):
        mid = lo + (hi - lo) / 2
        if signed(mid) < 0:
            lo = mid
        else:
            hi = mid
    return lo + (hi - lo) / 2

def fmt(dt):
    return dt.strftime("%H:%M:%S %Z") if dt else "— (never reaches)"

def main():
    p = argparse.ArgumentParser(description="Offline sun and moon for a place and day.")
    p.add_argument("day", nargs="?", default=date.today().isoformat())
    p.add_argument("--lat", type=float, default=43.65, help="latitude, north positive (default Toronto)")
    p.add_argument("--lon", type=float, default=-79.38, help="longitude, east positive (default Toronto)")
    p.add_argument("--tz", default="America/Toronto")
    p.add_argument("--seasons", type=int, metavar="YEAR", help="also print equinox/solstice instants")
    a = p.parse_args()
    day = date.fromisoformat(a.day)
    tz = ZoneInfo(a.tz)
    s = sun_day(day, a.lat, a.lon, tz)
    print(f"{day.isoformat()}  lat {a.lat}  lon {a.lon}  {a.tz}")
    for k in ["astronomical_dawn", "nautical_dawn", "civil_dawn", "sunrise",
              "solar_noon", "sunset", "civil_dusk", "nautical_dusk", "astronomical_dusk"]:
        print(f"  {k:20s} {fmt(s[k])}")
    if "day_length" in s:
        secs = int(s["day_length"].total_seconds())
        print(f"  {'day_length':20s} {secs//3600}h {secs%3600//60:02d}m {secs%60:02d}s")
    print(f"  {'declination':20s} {s['declination_deg']:+.2f} deg   noon altitude {s['noon_altitude_deg']:.1f} deg")
    noon_utc = s["solar_noon"].astimezone(timezone.utc)
    age, illum, name = moon_phase(noon_utc)
    print(f"  {'moon':20s} {name}, age {age:.1f} d, {illum*100:.0f}% lit (mean phase)")
    if a.seasons:
        for label, lon_ in [("March equinox", 0), ("June solstice", 90),
                            ("September equinox", 180), ("December solstice", 270)]:
            inst = season_instant(a.seasons, lon_)
            print(f"  {label:20s} {inst.astimezone(tz).strftime('%Y-%m-%d %H:%M:%S %Z')}")

if __name__ == "__main__":
    main()
