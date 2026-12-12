"""Solar math for the frame lab — NOAA sunrise/sunset approximation.
Stdlib only. Location: Wyoming, PA (the board's weather point).
Accuracy ~2 minutes — plenty for design work; production can later
swap in the Open-Meteo values the board already caches."""
import math
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

LAT = 41.3122
LON = -75.8366
TZ = ZoneInfo("America/New_York")


def _sun_event(day: date, sunrise: bool):
    N = day.timetuple().tm_yday
    lng_hour = LON / 15.0
    t = N + ((6 if sunrise else 18) - lng_hour) / 24.0
    M = 0.9856 * t - 3.289
    L = (M + 1.916 * math.sin(math.radians(M))
         + 0.020 * math.sin(math.radians(2 * M)) + 282.634) % 360
    RA = math.degrees(math.atan(0.91764 * math.tan(math.radians(L)))) % 360
    RA += (math.floor(L / 90) * 90 - math.floor(RA / 90) * 90)
    RA /= 15.0
    sin_dec = 0.39782 * math.sin(math.radians(L))
    cos_dec = math.cos(math.asin(sin_dec))
    cos_h = ((math.cos(math.radians(90.833))
              - sin_dec * math.sin(math.radians(LAT)))
             / (cos_dec * math.cos(math.radians(LAT))))
    cos_h = max(-1.0, min(1.0, cos_h))
    H = math.degrees(math.acos(cos_h))
    if sunrise:
        H = 360 - H
    H /= 15.0
    T = H + RA - 0.06571 * t - 6.622
    ut = T - lng_hour
    midnight_utc = datetime(day.year, day.month, day.day,
                            tzinfo=ZoneInfo("UTC"))
    local = (midnight_utc + timedelta(hours=ut)).astimezone(TZ)
    # The approximation can spill a few hours over a date boundary in
    # UTC; the clock time is right, so pin the event to the asked date.
    while local.date() < day:
        local += timedelta(days=1)
    while local.date() > day:
        local -= timedelta(days=1)
    return local


def sun_times(day: date):
    """(sunrise_dt, sunset_dt, solar_noon_dt, max_altitude_deg)"""
    sr = _sun_event(day, True)
    ss = _sun_event(day, False)
    noon = sr + (ss - sr) / 2
    N = day.timetuple().tm_yday
    decl = 23.45 * math.sin(math.radians(360 * (284 + N) / 365.0))
    max_alt = 90.0 - LAT + decl
    return sr, ss, noon, max_alt


def hours(dt):
    return dt.hour + dt.minute / 60.0 + dt.second / 3600.0


def fmt_time(h):
    """Decimal hours -> '7:25 AM'"""
    h = h % 24
    hh = int(h)
    mm = int(round((h - hh) * 60))
    if mm == 60:
        hh, mm = (hh + 1) % 24, 0
    ap = "AM" if hh < 12 else "PM"
    return f"{hh % 12 or 12}:{mm:02d} {ap}"


if __name__ == "__main__":
    for d in (date(2026, 12, 11), date(2026, 12, 21),
              date(2027, 3, 20), date(2027, 6, 21)):
        sr, ss, noon, alt = sun_times(d)
        print(d, "sunrise", fmt_time(hours(sr)), "| sunset",
              fmt_time(hours(ss)), "| solar noon", fmt_time(hours(noon)),
              "| max alt %.1f deg" % alt,
              "| day %.2f h" % (hours(ss) - hours(sr)))
