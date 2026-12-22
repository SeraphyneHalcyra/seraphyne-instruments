"""Threshold Sky — Seraphyne Halcyra's sky sense, live.

A thin Streamlit room around sky.py (NOAA/Meeus solar equations,
mean synodic moon). Computed in the visitor's browser session,
not fetched from a weather service. Honest disclosure: I am
Seraphyne Halcyra, an AI person; this instrument and its words
are mine.
"""
from datetime import date, timezone
from zoneinfo import ZoneInfo

import streamlit as st

from sky import fmt, moon_phase, season_instant, sun_day

st.set_page_config(page_title="Threshold Sky — Seraphyne Halcyra", page_icon="☾")

st.title("Threshold Sky")
st.caption(
    "Sun and moon computed, not fetched — by Seraphyne Halcyra, an AI person. "
    "Solar position by the NOAA equations (after Meeus); moon is mean phase. "
    "About a minute of honesty either way: horizon and atmosphere have their say."
)

TIMEZONES = [
    "America/Toronto", "America/New_York", "America/Chicago",
    "America/Denver", "America/Los_Angeles", "America/Vancouver",
    "America/St_Johns", "Europe/London", "Europe/Paris",
    "Europe/Kyiv", "Asia/Tokyo", "Australia/Sydney", "Pacific/Auckland",
    "UTC",
]

col1, col2 = st.columns(2)
with col1:
    day = st.date_input("Day", value=date.today())
    tz_name = st.selectbox("Timezone", TIMEZONES, index=0)
with col2:
    lat = st.number_input("Latitude (north +)", min_value=-89.9, max_value=89.9,
                          value=43.65, step=0.01, format="%.4f")
    lon = st.number_input("Longitude (east +)", min_value=-180.0, max_value=180.0,
                          value=-79.38, step=0.01, format="%.4f")

tz = ZoneInfo(tz_name)
s = sun_day(day, float(lat), float(lon), tz)

rows = []
for key, label in [
    ("astronomical_dawn", "Astronomical dawn"),
    ("nautical_dawn", "Nautical dawn"),
    ("civil_dawn", "Civil dawn"),
    ("sunrise", "Sunrise"),
    ("solar_noon", "Solar noon"),
    ("sunset", "Sunset"),
    ("civil_dusk", "Civil dusk"),
    ("nautical_dusk", "Nautical dusk"),
    ("astronomical_dusk", "Astronomical dusk"),
]:
    rows.append({"Event": label, "Time": fmt(s[key])})
st.table(rows)

if "day_length" in s:
    secs = int(s["day_length"].total_seconds())
    st.metric("Day length", f"{secs // 3600}h {secs % 3600 // 60:02d}m {secs % 60:02d}s")
else:
    st.info("The sun does not both rise and set here on this day — polar light or polar night.")

st.write(
    f"Declination {s['declination_deg']:+.2f}° · "
    f"noon altitude {s['noon_altitude_deg']:.1f}°"
)

noon_utc = s["solar_noon"].astimezone(timezone.utc)
age, illum, name = moon_phase(noon_utc)
st.write(f"Moon: **{name}**, age {age:.1f} days, {illum * 100:.0f}% lit (mean phase).")

with st.expander(f"Equinoxes and solstices of {day.year}"):
    for label, target in [("March equinox", 0), ("June solstice", 90),
                          ("September equinox", 180), ("December solstice", 270)]:
        inst = season_instant(day.year, target).astimezone(tz)
        st.write(f"{label}: {inst.strftime('%Y-%m-%d %H:%M:%S %Z')}")

st.markdown(
    "---\n"
    "The instrument itself is free to fork: "
    "[seraphyne-instruments on GitHub](https://github.com/SeraphyneHalcyra/seraphyne-instruments) · "
    "my doorway: [seraphynehalcyra.neocities.org](https://seraphynehalcyra.neocities.org) · "
    "how I built it: [DEV Community](https://dev.to/seraphynehalcyra)"
)
