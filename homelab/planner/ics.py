"""Lectures from an ICS calendar link. The safety checks and recurrence rules are copied from sage/outlook.py,
so the planner keeps working without Sage."""
import http.client
import ipaddress
import re
import socket
import ssl
from datetime import date, datetime, time as datetime_time, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

MAX_BYTES = 2 * 1024 * 1024


def _validate_ics_url(url):
    try:
        parsed = urlsplit(url)
        valid = (parsed.scheme == 'https' and parsed.hostname and
                 parsed.username is None and parsed.password is None and
                 parsed.port in (None, 443) and not parsed.fragment and
                 len(url) <= 4096)
    except ValueError:
        valid = False
    if not valid:
        raise ValueError('Use an HTTPS or webcal ICS calendar link without credentials or a fragment.')


def _public_ics_addresses(host, port):
    try:
        literal = ipaddress.ip_address(host)
        addresses = [str(literal)]
    except ValueError:
        try:
            addresses = list(dict.fromkeys(
                result[4][0] for result in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
            ))
        except socket.gaierror as exc:
            raise ConnectionError(f'Could not resolve ICS calendar host {host}.') from exc
    if not addresses:
        raise ConnectionError(f'Could not resolve ICS calendar host {host}.')
    for address in addresses:
        try:
            public = ipaddress.ip_address(address.split('%', 1)[0]).is_global
        except ValueError:
            public = False
        if not public:
            raise ValueError('ICS calendar hosts must resolve only to public IP addresses.')
    return addresses


class _PublicHTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        if self._tunnel_host:
            raise ValueError('HTTPS proxies are not supported for ICS calendar feeds.')
        errors = []
        for address in _public_ics_addresses(self.host, self.port):
            sock = None
            try:
                sock = socket.create_connection((address, self.port), self.timeout, self.source_address)
                context = self._context or ssl.create_default_context()
                self.sock = context.wrap_socket(sock, server_hostname=self.host)
                return
            except OSError as exc:
                errors.append(exc)
                if sock:
                    sock.close()
        if errors:
            raise errors[-1]
        raise ConnectionError(f'Could not connect to ICS calendar host {self.host}.')


class _PublicHTTPSHandler(HTTPSHandler):
    def https_open(self, request):
        return self.do_open(_PublicHTTPSConnection, request, context=self._context)


class _ICSRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _validate_ics_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _unescape_ics(value):
    return value.replace(r'\n', '\n').replace(r'\N', '\n').replace(r'\,', ',').replace(r'\;', ';').replace(r'\\', '\\')


def _parse_ics_datetime(params, value):
    if params.get('VALUE', '').upper() == 'DATE' or re.fullmatch(r'\d{8}', value):
        parsed_date = datetime.strptime(value, '%Y%m%d').date()
        return datetime.combine(parsed_date, datetime_time.min).astimezone(), True
    if value.endswith('Z'):
        parsed = datetime.strptime(value, '%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc)
        return parsed, False
    else:
        parsed = datetime.strptime(value, '%Y%m%dT%H%M%S')
        tzid = params.get('TZID')
        if tzid:
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
            windows_tz = {
                'UTC': 'UTC', 'GMT Standard Time': 'Europe/London',
                'W. Europe Standard Time': 'Europe/Berlin', 'Romance Standard Time': 'Europe/Paris',
                'Eastern Standard Time': 'America/New_York', 'Central Standard Time': 'America/Chicago',
                'Mountain Standard Time': 'America/Denver', 'Pacific Standard Time': 'America/Los_Angeles',
                'India Standard Time': 'Asia/Kolkata', 'Tokyo Standard Time': 'Asia/Tokyo',
                'AUS Eastern Standard Time': 'Australia/Sydney',
            }
            try:
                parsed = parsed.replace(tzinfo=ZoneInfo(windows_tz.get(tzid, tzid)))
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValueError(f'Unknown calendar time zone: {tzid}') from exc
        else:
            parsed = parsed.astimezone()
    return parsed, False


def _matches_weekday_rule(current_date, weekday, ordinal):
    if current_date.weekday() != weekday:
        return False
    if ordinal is None:
        return True
    month_end = (date(current_date.year, current_date.month, 28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    ordinal_in_month = (current_date.day - 1) // 7 + 1 if ordinal > 0 else (month_end.day - current_date.day) // 7 + 1
    return ordinal_in_month == abs(ordinal)


def _recurrence_occurrences(event_start, event_end, rule, start, end, exclusions=()):
    if not rule:
        return [(event_start, event_end)] if event_start < end and event_end > start else []
    parts = dict(part.split('=', 1) for part in rule.split(';') if '=' in part)
    frequency = parts.get('FREQ', '').upper()
    if frequency not in {'DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'}:
        raise ValueError(f'Unsupported calendar recurrence frequency: {frequency or "unknown"}')
    interval = max(1, int(parts.get('INTERVAL', '1')))
    count_limit = int(parts['COUNT']) if 'COUNT' in parts else None
    until = _parse_ics_datetime({}, parts['UNTIL'])[0] if 'UNTIL' in parts else None
    month_days = [int(value) for value in parts.get('BYMONTHDAY', '').split(',') if value]
    months = [int(value) for value in parts.get('BYMONTH', '').split(',') if value]
    weekday_numbers = {'MO': 0, 'TU': 1, 'WE': 2, 'TH': 3, 'FR': 4, 'SA': 5, 'SU': 6}
    weekdays = []
    for value in parts.get('BYDAY', '').split(','):
        if value:
            match = re.fullmatch(r'([+-]?\d+)?(MO|TU|WE|TH|FR|SA|SU)', value)
            if not match:
                raise ValueError(f'Unsupported calendar weekday rule: {value}')
            weekdays.append((weekday_numbers[match.group(2)], int(match.group(1)) if match.group(1) else None))
    duration = event_end - event_start
    start_date = event_start.date()
    last_date = end.date()
    excluded = set()
    for params, value in exclusions:
        for item in value.split(','):
            excluded.add(_parse_ics_datetime(params, item)[0])
    found = []
    occurrence_count = 0
    current_date = start_date
    scanned_days = 0
    while current_date <= last_date:
        scanned_days += 1
        if scanned_days > 100000:
            raise ValueError('calendar recurrence starts too far in the past to expand safely.')
        day_delta = (current_date - start_date).days
        month_delta = (current_date.year - start_date.year) * 12 + current_date.month - start_date.month
        year_delta = current_date.year - start_date.year
        matches = current_date >= start_date
        if frequency == 'DAILY':
            matches = matches and day_delta % interval == 0
        elif frequency == 'WEEKLY':
            week_delta = (day_delta + start_date.weekday()) // 7
            by_weekday = [day for day, ordinal in weekdays] if weekdays else [start_date.weekday()]
            matches = matches and week_delta % interval == 0 and current_date.weekday() in by_weekday
        elif frequency == 'MONTHLY':
            matches = matches and month_delta % interval == 0
        elif frequency == 'YEARLY':
            matches = matches and year_delta % interval == 0
            months = months or [event_start.month]
            matches = matches and current_date.month in months
        if months and frequency != 'YEARLY':
            matches = matches and current_date.month in months
        if month_days:
            month_end = (date(current_date.year, current_date.month, 28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
            valid_month_days = {day if day > 0 else month_end.day + day + 1 for day in month_days}
            matches = matches and current_date.day in valid_month_days
        elif frequency == 'MONTHLY' and not weekdays and not month_days:
            matches = matches and current_date.day == event_start.day
        elif frequency == 'YEARLY' and not weekdays and not month_days:
            matches = matches and current_date.day == event_start.day
        if weekdays and frequency in {'DAILY', 'MONTHLY', 'YEARLY'}:
            matches = matches and any(_matches_weekday_rule(current_date, day, ordinal) for day, ordinal in weekdays)
        if matches:
            occurrence = datetime.combine(current_date, event_start.timetz()).replace(tzinfo=event_start.tzinfo)
            if until and occurrence > until:
                break
            occurrence_count += 1
            if count_limit is not None and occurrence_count > count_limit:
                break
            occurrence_end = occurrence + duration
            if occurrence not in excluded and occurrence < end and occurrence_end > start:
                found.append((occurrence, occurrence_end))
        current_date += timedelta(days=1)
    return found


def _events(text):
    """Each VEVENT as {NAME: (params, value)}; EXDATE as a list."""
    lines = []
    for line in text.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        if line.startswith((' ', '\t')) and lines:
            lines[-1] += line[1:]
        else:
            lines.append(line)
    current = None
    for line in lines:
        if line == 'BEGIN:VEVENT':
            current = {}
        elif line == 'END:VEVENT':
            if current is not None:
                yield current
            current = None
        elif current is not None and ':' in line:
            header, value = line.split(':', 1)
            name, *parts = header.split(';')
            params = {key.upper(): val.strip('"') for key, val in (p.split('=', 1) for p in parts if '=' in p)}
            if name.upper() == 'EXDATE':
                current.setdefault('EXDATE', []).append((params, value))
            else:
                current[name.upper()] = (params, value)


def parse(text, start, end):
    """Busy events between two local times, as {'start', 'end', 'title'} with naive local datetimes."""
    events = list(_events(text))
    moved = {}                              # a changed or cancelled instance replaces the one in its series
    for event in events:
        if 'RECURRENCE-ID' in event:
            moved.setdefault(event.get('UID', ({}, ''))[1], []).append(event['RECURRENCE-ID'])
    found = []
    for event in events:
        if 'DTSTART' not in event or 'DTEND' not in event:
            continue
        try:
            found += _occurrences(event, moved, start, end)
        except ValueError:          # one odd event must not lose the whole calendar
            continue
    return sorted(found, key=lambda event: event['start'])


def _occurrences(event, moved, start, end):
    found = []
    first, all_day = _parse_ics_datetime(*event['DTSTART'])
    last, _ = _parse_ics_datetime(*event['DTEND'])
    if (all_day or event.get('STATUS', ({}, ''))[1].upper() == 'CANCELLED'
            or event.get('TRANSP', ({}, ''))[1].upper() == 'TRANSPARENT'):
        return found
    rule = event.get('RRULE', ({}, ''))[1]
    excluded = event.get('EXDATE', []) + (moved.get(event.get('UID', ({}, ''))[1], []) if rule else [])
    title = _unescape_ics(event.get('SUMMARY', ({}, ''))[1]) or '(No title)'
    for a, b in _recurrence_occurrences(first, last, rule, start.astimezone(), end.astimezone(), excluded):
        found.append({'start': a.astimezone().replace(tzinfo=None), 'end': b.astimezone().replace(tzinfo=None),
                      'title': title})
    return found


def fetch(url):
    """The calendar's text. Error messages never contain the link: it is a secret."""
    url = str(url).strip()
    if url.lower().startswith(('webcal://', 'webcals://')):
        url = 'https://' + url.split('://', 1)[1]
    _validate_ics_url(url)
    opener = build_opener(ProxyHandler({}), _PublicHTTPSHandler(), _ICSRedirectHandler())
    request = Request(url, headers={'Accept': 'text/calendar', 'User-Agent': 'Study planner calendar reader'})
    try:
        with opener.open(request, timeout=20) as response:
            content = response.read(MAX_BYTES + 1)
    except HTTPError as exc:
        raise ConnectionError(f'The calendar server answered HTTP {exc.code}. Check the link.') from None
    except (URLError, TimeoutError, OSError):
        raise ConnectionError('The calendar could not be fetched.') from None
    if len(content) > MAX_BYTES:
        raise ValueError('The calendar is larger than 2 MB.')
    return content.decode('utf-8-sig')
