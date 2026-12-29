"""What to do when. build() is pure: the same settings, history, lectures and time give the same plan.

Nothing planned is stored, so a missed block is simply planned again."""
from datetime import date, datetime, timedelta

SHEET, BREAK, SHORTEST = 90, 15, 30        # minutes
FINISHED = ('got', 'struggled', 'couldnt')


def _floor(t):
    return t.replace(minute=t.minute - t.minute % 15, second=0, microsecond=0)


def _ceil(t):
    down = _floor(t)
    return down if down == t else down + timedelta(minutes=15)


def _mins(a, b):
    return int((b - a).total_seconds() // 60)


def _clock(day, text):
    return datetime.combine(day, datetime.strptime(text, '%H:%M').time())


def _without(gaps, a, b):
    out = []
    for start, end in gaps:
        if b <= start or a >= end:
            out.append((start, end))
            continue
        if start < a:
            out.append((start, a))
        if b < end:
            out.append((b, end))
    return out


def free_gaps(config, lectures, day):
    """The free stretches of one day: its windows minus work and lectures."""
    gaps = [(_clock(day, a), _clock(day, b)) for a, b in config['windows'].get(str(day.weekday()), [])]
    for slot in config['busy']:
        if slot['day'] == day.weekday():
            gaps = _without(gaps, _clock(day, slot['start']), _clock(day, slot['end']))
    for lecture in lectures:
        gaps = _without(gaps, lecture['start'], lecture['end'])
    return sorted(gaps)


def _opens(subject, number, lectures):
    """Sheet N opens in course week N, after that week's first lecture of this subject if there is one."""
    start = date.fromisoformat(subject['start'])
    monday = datetime.combine(start - timedelta(days=start.weekday()), datetime.min.time()) + timedelta(weeks=number - 1)
    word = (subject['match'] or subject['name']).lower()
    ends = [lec['end'] for lec in lectures
            if word in lec['title'].lower() and monday <= lec['start'] < monday + timedelta(weeks=1)]
    return min(ends, default=monday)


def _sheet_tasks(subject, history, lectures):
    """The subject's unfinished sheets, lowest first."""
    tasks = []
    for number in range(subject['sheets_done'] + 1, subject['sheets'] + 1):
        key = f"{subject['id']}:sheet:{number}"
        mine = [r for r in history if r['key'] == key]
        if any(r['result'] in FINISHED for r in mine):
            continue
        spent = sum(r['minutes'] for r in mine if r['result'] == 'unfinished')
        tasks.append({'key': key, 'kind': 'sheet', 'left': max(SHORTEST, SHEET - spent),
                      'opens': _opens(subject, number, lectures),
                      'title': f"{subject['name']}: sheet {number}, without notes"})
    return tasks


def _progress(subject, history, today):
    latest = {}
    for r in history:
        if r['key'].startswith(subject['id'] + ':sheet:') and r['result'] in FINISHED:
            latest[r['key']] = r['result']
    return {'done': min(subject['sheets'], subject['sheets_done'] + len(latest)), 'total': subject['sheets'],
            'got': sum(1 for result in latest.values() if result == 'got'),
            'days': max(0, (date.fromisoformat(subject['exam']) - today).days)}


def build(config, history, lectures, now, current=None):
    today = now.date()
    monday = today - timedelta(days=today.weekday())
    week = [monday + timedelta(days=i) for i in range(7)]

    earliest = _floor(now)
    if history:
        earliest = max(earliest, _ceil(datetime.fromisoformat(history[-1]['at']) + timedelta(minutes=BREAK)))
    blocks = []
    if current:
        blocks.append(current)
        earliest = max(earliest, current['end'] + timedelta(minutes=BREAK))

    free = sum(_mins(a, b) for day in week for a, b in free_gaps(config, lectures, day))
    budget = min(round(config['week_hours'] * 60 * 0.8), free)
    budget -= sum(r['minutes'] for r in history if r['result'] != 'skip' and ':act:' not in r['key']
                  and datetime.fromisoformat(r['at']).date() >= monday)
    if current and current['kind'] != 'activity':
        budget -= _mins(current['start'], current['end'])

    subjects = {s['id']: s for s in config['subjects']}
    tasks = {sid: _sheet_tasks(s, history, lectures) for sid, s in subjects.items()
             if date.fromisoformat(s['exam']) > today}
    if current:
        tasks = {sid: [t for t in own if t['key'] != current['key']] for sid, own in tasks.items()}
    skipped = {r['key'] for r in history
               if r['result'] == 'skip' and datetime.fromisoformat(r['at']).date() == today}

    for day in week[today.weekday():]:
        for start, end in free_gaps(config, lectures, day):
            cursor = max(_ceil(start), earliest)
            while budget > 0:
                room = min(_mins(cursor, end), budget)
                ready, later = {}, []
                for sid, own in tasks.items():
                    exam = date.fromisoformat(subjects[sid]['exam'])
                    for task in own:
                        if day >= exam or (day == today and task['key'] in skipped) or room < min(SHORTEST, task['left']):
                            continue
                        if task['opens'] <= cursor:
                            ready.setdefault(sid, []).append(task)
                        else:
                            later.append(_ceil(task['opens']))
                if not ready:
                    if later and min(later) < end:
                        cursor = min(later)
                        continue
                    break
                last = [b['ref'] for b in blocks if b['kind'] != 'activity'][-2:]
                choice = sorted(ready, key=lambda sid: (
                    len(last) == 2 and last == [sid, sid],
                    -subjects[sid]['difficulty'] * sum(t['left'] for t in ready[sid])
                    / max(1, (date.fromisoformat(subjects[sid]['exam']) - day).days), sid))[0]
                task = ready[choice][0]
                size = min(task['left'], room)
                stop = cursor + timedelta(minutes=size)
                blocks.append({'key': task['key'], 'kind': task['kind'], 'ref': choice, 'title': task['title'],
                               'start': cursor, 'end': stop})
                budget -= size
                if size >= task['left']:
                    tasks[choice].remove(task)
                else:
                    task['left'] = max(SHORTEST, task['left'] - size)
                cursor = _ceil(stop + timedelta(minutes=BREAK))

    return {'blocks': sorted(blocks, key=lambda b: b['start']), 'short': {},
            'progress': {sid: _progress(s, history, today) for sid, s in subjects.items()}}
