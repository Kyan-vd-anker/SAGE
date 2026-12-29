"""What to do when. build() is pure: the same settings, history, lectures and time give the same plan.

Nothing planned is stored, so a missed block is simply planned again."""
from datetime import date, datetime, timedelta

SHEET, BREAK, SHORTEST = 90, 15, 30        # minutes
FINISHED = ('got', 'struggled', 'couldnt')
REDO, EXAM = 45, 180                        # minutes
REDO_AFTER = {'couldnt': 3, 'struggled': 7, 'got': 21}   # days
EXAM_WINDOW = 21                            # days before the exam in which past exams come out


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
    gaps = []
    for a, b in sorted((_clock(day, a), _clock(day, b)) for a, b in config['windows'].get(str(day.weekday()), [])):
        if gaps and a <= gaps[-1][1]:
            gaps[-1] = (gaps[-1][0], max(gaps[-1][1], b))
        else:
            gaps.append((a, b))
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


def _redo_tasks(subject, history, exam):
    """Finished sheets that are due again. A past exam under 60% makes the shaky ones due at once."""
    latest = {}
    for r in history:
        if r['key'].startswith(subject['id'] + ':sheet:') and r['result'] in FINISHED:
            latest[r['key']] = r
    due = {key: min(date.fromisoformat(r['at'][:10]) + timedelta(days=REDO_AFTER[r['result']]),
                    exam - timedelta(days=1)) for key, r in latest.items()}
    low = [r['at'] for r in history if r['key'].startswith(subject['id'] + ':exam:')
           and r['score'] is not None and r['score'] < 60]
    if low:
        when = max(low)
        shaky = [k for k in latest if latest[k]['result'] != 'got'] or sorted(latest, key=lambda k: latest[k]['at'])[:3]
        for key in shaky:
            if latest[key]['at'] <= when:
                due[key] = min(exam - timedelta(days=1), max(date.fromisoformat(when[:10]),
                                                             date.fromisoformat(latest[key]['at'][:10]) + timedelta(days=1)))
    due = {key: day for key, day in due.items() if day > date.fromisoformat(latest[key]['at'][:10])}
    tasks = []
    for key in sorted(due, key=lambda k: (due[k], int(k.rsplit(':', 1)[1]))):
        number = key.rsplit(':', 1)[1]
        tasks.append({'key': key, 'kind': 'redo', 'left': REDO, 'opens': datetime.combine(due[key], datetime.min.time()),
                      'title': f"{subject['name']}: sheet {number} again, without notes"})
    return tasks


def _exam_tasks(subject, history, exam):
    opens = datetime.combine(exam - timedelta(days=EXAM_WINDOW), datetime.min.time())
    tasks = []
    for number in range(subject['exams_done'] + 1, subject['exams'] + 1):
        key = f"{subject['id']}:exam:{number}"
        mine = [r for r in history if r['key'] == key]
        if any(r['result'] in FINISHED for r in mine):
            continue
        spent = sum(r['minutes'] for r in mine if r['result'] == 'unfinished')
        tasks.append({'key': key, 'kind': 'exam', 'left': max(SHORTEST, EXAM - spent), 'opens': opens,
                      'title': f"{subject['name']}: past exam {number}, timed"})
    return tasks


def _place_activities(config, history, lectures, week, today, now, earliest, current, blocks):
    """Sport and the like go in first; study fills what is left."""
    taken = [(b['start'], b['end']) for b in blocks]
    for act in sorted(config['activities'], key=lambda a: not a['at']):
        iso = today.isocalendar()
        mine = [r for r in history if r['key'].startswith(f"{act['id']}:act:{iso[0]}-{iso[1]}:")]
        done = [r for r in mine if r['result'] == 'done']
        used = {r['key'] for r in mine} | ({current['key']} if current else set())
        busy_days = {date.fromisoformat(r['at'][:10]) for r in mine}
        if current and current['ref'] == act['id']:
            busy_days.add(current['start'].date())
        wanted = act['per_week'] - len(done) - (1 if current and current['ref'] == act['id'] else 0)
        days = [d for d in week if d >= today and d not in busy_days]
        days.sort(key=lambda d: (d.weekday() not in act['days'], d))
        number = 0
        for day in days:
            if wanted <= 0:
                break
            length = timedelta(minutes=act['minutes'])
            if act['at']:
                if day.weekday() not in act['days']:
                    continue
                start = _clock(day, act['at'])
                blocked = [(lec['start'], lec['end']) for lec in lectures] + taken
                blocked += [(_clock(day, x['start']), _clock(day, x['end'])) for x in config['busy']
                            if x['day'] == day.weekday()]
                if start + length <= now or any(a < start + length and b > start for a, b in blocked):
                    continue
            else:
                gaps = free_gaps(config, lectures, day)
                for a, b in taken:
                    gaps = _without(gaps, a - timedelta(minutes=BREAK), b + timedelta(minutes=BREAK))
                start = next((max(_ceil(a), earliest) for a, b in gaps
                              if max(_ceil(a), earliest) + length <= b), None)
                if start is None:
                    continue
            number += 1
            while f"{act['id']}:act:{iso[0]}-{iso[1]}:{number}" in used:
                number += 1
            blocks.append({'key': f"{act['id']}:act:{iso[0]}-{iso[1]}:{number}", 'kind': 'activity', 'ref': act['id'],
                           'title': act['name'], 'start': start, 'end': start + length})
            taken.append((start, start + length))
            wanted -= 1


def _shortfall(config, lectures, subjects, tasks, week, today):
    """Hours that will not fit before each exam, earlier exams served first."""
    free = sum(_mins(a, b) for day in week for a, b in free_gaps(config, lectures, day))
    weekly = min(config['week_hours'] * 60 * 0.8, free)
    needed, short = 0, {}
    for sid in sorted(tasks, key=lambda sid: (subjects[sid]['exam'], sid)):
        needed += sum(t['left'] for t in tasks[sid])
        capacity = (date.fromisoformat(subjects[sid]['exam']) - today).days / 7 * weekly
        if needed > capacity:
            short[sid] = round((needed - capacity) / 60, 1)
    return short


def _progress(subject, history, today):
    latest = {}
    for r in history:
        if (r['key'].startswith(subject['id'] + ':sheet:') and r['result'] in FINISHED
                and int(r['key'].rsplit(':', 1)[1]) > subject['sheets_done']):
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
    _place_activities(config, history, lectures, week, today, now, earliest, current, blocks)

    budget = min(round(config['week_hours'] * 60 * 0.8), free)
    budget -= sum(r['minutes'] for r in history if r['result'] != 'skip' and ':act:' not in r['key']
                  and datetime.fromisoformat(r['at']).date() >= monday)
    if current and current['kind'] != 'activity':
        budget -= _mins(current['start'], current['end'])

    subjects = {s['id']: s for s in config['subjects']}
    tasks = {}
    for sid, s in subjects.items():
        exam = date.fromisoformat(s['exam'])
        if exam > today:
            # the order is the priority inside a subject
            tasks[sid] = (_exam_tasks(s, history, exam) + _redo_tasks(s, history, exam)
                          + _sheet_tasks(s, history, lectures))
    short = _shortfall(config, lectures, subjects, tasks, week, today)
    worked = [r['key'] for r in history if r['at'][:10] == today.isoformat() and r['result'] != 'skip'
              and ':act:' not in r['key']]
    if current and current['kind'] != 'activity':
        exam_days = {(current['ref'], today)} if current['kind'] == 'exam' else set()
    else:
        exam_days = set()
    exam_days |= {(key.split(':')[0], today) for key in worked if ':exam:' in key}
    earlier = [key.split(':')[0] for key in worked]
    if current:
        tasks = {sid: [t for t in own if t['key'] != current['key']] for sid, own in tasks.items()}
    skipped = {r['key'] for r in history
               if r['result'] == 'skip' and datetime.fromisoformat(r['at']).date() == today}

    fixed = [(b['start'] - timedelta(minutes=BREAK), b['end'] + timedelta(minutes=BREAK)) for b in blocks]
    for day in week[today.weekday():]:
        gaps = free_gaps(config, lectures, day)
        for a, b in fixed:
            gaps = _without(gaps, a, b)
        for start, end in gaps:
            cursor = max(_ceil(start), earliest)
            while budget > 0:
                room = min(_mins(cursor, end), budget)
                ready, later = {}, []
                for sid, own in tasks.items():
                    exam = date.fromisoformat(subjects[sid]['exam'])
                    for task in own:
                        if day >= exam or (day == today and task['key'] in skipped) or room < min(SHORTEST, task['left']):
                            continue
                        if task['kind'] == 'exam' and ((sid, day) in exam_days or room < min(90, task['left'])):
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
                last = (earlier + [b['ref'] for b in blocks if b['kind'] != 'activity'])[-2:]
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
                if task['kind'] == 'exam':
                    exam_days.add((choice, day))
                if size >= task['left']:
                    tasks[choice].remove(task)
                else:
                    task['left'] = max(SHORTEST, task['left'] - size)
                cursor = _ceil(stop + timedelta(minutes=BREAK))

    return {'blocks': sorted(blocks, key=lambda b: b['start']), 'short': short,
            'progress': {sid: _progress(s, history, today) for sid, s in subjects.items()}}
