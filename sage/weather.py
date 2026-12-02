"""Today's weather for the daily brief, from Open-Meteo (free, no account or key).

Set SAGE_BRIEF_LOCATION to "lat,lon" (for example "52.37,4.90") or to a place name (looked up once, then remembered).
Nothing is sent unless it is set, and SAGE_WEB_SEARCH_ENABLED=false switches this off too. The only thing sent is that location.
Every failure (no network, slow answer, odd reply) returns None so the brief simply has no weather line."""
import json
import re
import urllib.parse
import urllib.request

from . import config, memory

TIMEOUT = 3
_FORECAST = 'https://api.open-meteo.com/v1/forecast'
_GEOCODE = 'https://geocoding-api.open-meteo.com/v1/search'
_LATLON = re.compile(r'^\s*(-?\d{1,2}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$')

_WMO = {0: 'clear', 1: 'mostly clear', 2: 'partly cloudy', 3: 'overcast', 45: 'foggy', 48: 'foggy', 51: 'light drizzle', 53: 'drizzle', 55: 'heavy drizzle',
        56: 'freezing drizzle', 57: 'freezing drizzle', 61: 'light rain', 63: 'rain', 65: 'heavy rain', 66: 'freezing rain', 67: 'freezing rain',
        71: 'light snow', 73: 'snow', 75: 'heavy snow', 77: 'snow grains', 80: 'light showers', 81: 'showers', 82: 'heavy showers',
        85: 'snow showers', 86: 'heavy snow showers', 95: 'thunderstorms', 96: 'thunderstorms with hail', 99: 'thunderstorms with hail'}


def _get(url):
    request = urllib.request.Request(url, headers={'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read(200_000))


def _valid(lat, lon):
    return -90 <= lat <= 90 and -180 <= lon <= 180


def location(text=None):
    """-> (lat, lon, label) or None. A place name is geocoded once and cached."""
    text = str(config.BRIEF_LOCATION if text is None else text).strip()
    if not text:
        return None
    match = _LATLON.match(text)
    if match:
        lat, lon = float(match.group(1)), float(match.group(2))
        return (lat, lon, '') if _valid(lat, lon) else None
    key = 'brief_geo:' + text.lower()
    try:
        cached = json.loads(memory._setting(key, '') or 'null')
        if isinstance(cached, list) and len(cached) == 3:
            return float(cached[0]), float(cached[1]), str(cached[2])
    except (ValueError, TypeError):
        pass
    try:
        data = _get(_GEOCODE + '?' + urllib.parse.urlencode({'name': text, 'count': 1, 'format': 'json'}))
        hit = (data.get('results') or [None])[0]
        found = (float(hit['latitude']), float(hit['longitude']), str(hit.get('name') or text)[:60])
    except Exception:
        return None
    if not _valid(found[0], found[1]):
        return None
    memory._set_setting(key, json.dumps(list(found)))
    return found


def brief_line(now=None):
    """One line like 'Weather in Amsterdam: partly cloudy, 8 to 14 degrees, 40% chance of rain.' or None."""
    if not str(config.BRIEF_LOCATION or '').strip() or not config.WEB_SEARCH_ENABLED:
        return None
    try:
        place = location()
        if not place:
            return None
        lat, lon, label = place
        data = _get(_FORECAST + '?' + urllib.parse.urlencode({
            'latitude': f'{lat:.4f}', 'longitude': f'{lon:.4f}', 'forecast_days': 1, 'timezone': 'auto',
            'daily': 'weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max'}))
        daily = data['daily']
        low, high = float(daily['temperature_2m_min'][0]), float(daily['temperature_2m_max'][0])
        words = _WMO.get(int(daily['weather_code'][0]), 'mixed weather')
        rain = daily.get('precipitation_probability_max', [None])[0]
        lo, hi = round(low), round(high)
        text = f'{words}, {lo} to {hi} degrees' if lo != hi else f'{words}, {hi} degrees'   # spelled out so it reads well aloud and survives a negative low
        if isinstance(rain, (int, float)) and rain >= 20:
            text += f', {rain:.0f}% chance of rain'
        return f"Weather{' in ' + label if label else ''}: {text}."
    except Exception:
        return None
