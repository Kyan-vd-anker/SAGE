"""When to print: Dutch day-ahead prices (EnergyZero) and the sun forecast (Open-Meteo), both without an account."""
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HOUR = 3600
PV_EFFICIENCY = 0.8      # panels rarely deliver their rated peak
HEAT_UP = 600            # seconds added to the slicer's time


def local_hour(stamp):
    return time.localtime(stamp).tm_hour       # compose.yml sets TZ=Europe/Amsterdam


def solar_share(irradiance, energy):
    """Which part of the printer's draw the panels cover, 0..1."""
    spare = energy['panel_kwp'] * irradiance * PV_EFFICIENCY - energy['house_watts']
    return min(1.0, max(0.0, spare / energy['printer_watts']))


def plan(now, seconds, prices, sun, energy, deadline, hour_of=local_hour):
    """(start time, why). prices and sun are {start of hour: value}; only hours with a published price are used.

    The cheapest whole print wins, not the cheapest first hour. Never waits past the deadline, except to stay
    inside the allowed start hours."""
    allowed = lambda t: energy['start_from'] <= hour_of(t) < energy['start_until']
    next_hour = (int(now) // HOUR + 1) * HOUR
    starts = [now] + [next_hour + i * HOUR for i in range(96)]
    first = next((t for t in starts if allowed(t)), now)
    if not prices:
        return first, 'no price data'
    end = max(prices) + HOUR

    def cost(start):
        total, t = 0.0, start
        while t < start + seconds:
            hour = int(t) // HOUR * HOUR
            if hour not in prices:
                return None
            step = min(hour + HOUR, start + seconds) - t
            total += prices[hour] * (1 - solar_share(sun.get(hour, 0), energy)) * step
            t += step
        return total

    priced = [(cost(t), t) for t in starts if t <= max(deadline, first) and t + seconds <= end and allowed(t)]
    if not priced:
        return first, 'prices do not reach far enough'
    best_cost, best = min(priced)
    sunny = solar_share(sun.get(int(best) // HOUR * HOUR, 0), energy) >= 0.5
    return best, 'sunny' if sunny else 'cheapest'


def _get(url):
    with urllib.request.urlopen(url, timeout=20) as response:
        return json.load(response)


def fetch_prices():
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1)
    stamp = '%Y-%m-%dT%H:%M:%S.000Z'
    query = urllib.parse.urlencode({'fromDate': today.strftime(stamp), 'tillDate': (today + timedelta(days=4)).strftime(stamp),
                                    'interval': 4, 'usageType': 1, 'inclBtw': 'true'})
    return {int(datetime.fromisoformat(row['readingDate'].replace('Z', '+00:00')).timestamp()): float(row['price'])
            for row in _get('https://api.energyzero.nl/v1/energyprices?' + query)['Prices']}


def fetch_sun(latitude, longitude):
    query = urllib.parse.urlencode({'latitude': round(latitude, 1), 'longitude': round(longitude, 1), 'tilt': 35,
                                    'azimuth': 0, 'hourly': 'global_tilted_irradiance', 'forecast_days': 3,
                                    'timeformat': 'unixtime'})
    hourly = _get('https://api.open-meteo.com/v1/forecast?' + query)['hourly']
    # Open-Meteo stamps an hour with its end.
    return {t - HOUR: v or 0 for t, v in zip(hourly['time'], hourly['global_tilted_irradiance'])}


class Planner:
    """Cached forecasts. refresh() does the network calls (own thread); everything else only reads."""

    def __init__(self, settings, clock=time.time):
        self.settings, self.clock = settings, clock      # settings() returns the current settings
        self.prices, self.sun, self.version = {}, {}, 0

    def refresh(self):
        energy = self.settings()['energy']
        for name, fetch in (('prices', fetch_prices), ('sun', lambda: fetch_sun(energy['latitude'], energy['longitude']))):
            try:
                setattr(self, name, fetch())
            except Exception as exc:        # keep the last good data
                print(f'Could not fetch {name}: {exc}', flush=True)
        cutoff = self.clock() - HOUR
        self.prices = {t: v for t, v in self.prices.items() if t > cutoff}
        self.version += 1

    def plan(self, seconds, added):
        energy = self.settings()['energy']
        now = self.clock()
        return plan(now, seconds + HEAT_UP, self.prices, self.sun, energy, added + energy['max_wait_hours'] * HOUR)

    def info(self):
        hour = int(self.clock()) // HOUR * HOUR
        upcoming = {t: v for t, v in self.prices.items() if t >= hour}
        cheapest = min(upcoming, key=upcoming.get) if upcoming else None
        return {'price': self.prices.get(hour), 'solar': solar_share(self.sun.get(hour, 0), self.settings()['energy']),
                'cheapest_at': cheapest, 'cheapest': upcoming.get(cheapest)}
