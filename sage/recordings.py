"""Recordings: a phone recording is streamed to disk, transcribed, summarized in several passes and shown on the Recordings page.
This file holds storage and the upload; the transcribe-and-summarize pipeline is further down."""
import json
import re
from pathlib import Path

from . import config, db, events, jobs, llm, voice

ALLOWED = ('.m4a', '.mp3', '.wav', '.aac', '.ogg', '.opus', '.flac', '.webm', '.mp4')
MAX_BYTES = 2 * 1024 ** 3
MAX_SECONDS = 6 * 3600
CHUNK_WORDS = 2500
_BLOCK = 1024 * 1024


def audio_dir():
    folder = config.DATA / 'recordings'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _looks_like_audio(head, ext):
    """The first bytes must look like audio, so a text file renamed to .mp3 is refused."""
    if head[:3] == b'ID3' or head[:4] in (b'OggS', b'fLaC', b'\x1a\x45\xdf\xa3') or head[4:8] == b'ftyp':
        return True
    if head[:4] == b'RIFF' and head[8:12] == b'WAVE':
        return True
    return len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0      # MPEG or ADTS frame sync


def set_status(recording_id, status, progress=None, error=''):
    if progress is None:
        db.execute('UPDATE recordings SET status=?,error=?,updated_at=? WHERE id=?', (status, error, db.now(), recording_id))
    else:
        db.execute('UPDATE recordings SET status=?,progress=?,error=?,updated_at=? WHERE id=?', (status, progress, error, db.now(), recording_id))


def get(recording_id):
    rows = db.rows('SELECT * FROM recordings WHERE id=?', (int(recording_id),))
    return rows[0] if rows else None


def listing():
    return db.rows("SELECT id,title,kind,status,progress,duration_s,error,created_at,updated_at,result_json<>'' AS has_result "
                   'FROM recordings ORDER BY id DESC LIMIT 200')


def audio_path(recording_id):
    row = get(recording_id)
    path = audio_dir() / row['audio_name'] if row and row['audio_name'] else None
    return path if path and path.is_file() else None


def delete(recording_id):
    row = get(recording_id)
    if not row:
        return False
    for path in audio_dir().glob(f'{int(recording_id)}.*'):
        path.unlink(missing_ok=True)
    db.execute('DELETE FROM recordings WHERE id=?', (int(recording_id),))
    return True


def save_upload(reader, length, name, title='', kind='auto'):
    """Stream `length` bytes from reader.read(n) to data/recordings/<id>.<ext>, then queue the job. Returns the recording id.
    Raises ValueError (safe to show) for a bad name, type or size, or when the body ends early; nothing is left behind then."""
    name = Path(str(name or '')).name
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED:
        raise ValueError('Supported audio: ' + ', '.join(ALLOWED))
    if not 1 <= length <= MAX_BYTES:
        raise ValueError(f'The file must be between 1 byte and {MAX_BYTES // 1024 ** 3} GB')
    if kind not in ('auto', 'meeting', 'lecture'):
        kind = 'auto'
    title = (str(title or '').strip() or Path(name).stem)[:160]
    stamp = db.now()
    rid = db.execute('INSERT INTO recordings(title,kind,status,audio_name,created_at,updated_at) VALUES(?,?,?,?,?,?)', (title, kind, 'uploading', '', stamp, stamp))
    final = audio_dir() / f'{rid}{ext}'
    part = final.with_name(final.name + '.part')
    try:
        received = 0
        with open(part, 'wb') as out:
            while received < length:
                block = reader.read(min(_BLOCK, length - received))
                if not block:
                    break
                if received == 0 and not _looks_like_audio(block[:16], ext):
                    raise ValueError('That file does not look like audio')
                out.write(block)
                received += len(block)
        if received != length:
            raise ValueError('The upload ended before the whole file arrived')
        part.replace(final)
        db.execute("UPDATE recordings SET audio_name=?,status='uploaded',updated_at=? WHERE id=?", (final.name, db.now(), rid))
        jobs.create(f'Recording: {title}', 'Transcribe and summarize this recording.', 'recording', json.dumps({'recording_id': rid}))
    except BaseException:
        part.unlink(missing_ok=True)
        final.unlink(missing_ok=True)
        db.execute('DELETE FROM recordings WHERE id=?', (rid,))
        raise
    return rid


# ---- transcribe and summarize -------------------------------------------------------------------------------------------

def stamp(seconds):
    seconds = int(max(0, seconds))
    hours, rest = divmod(seconds, 3600)
    return f'{hours}:{rest // 60:02d}:{rest % 60:02d}' if hours else f'{rest // 60}:{rest % 60:02d}'


def chunks(segments, words=None):
    """Group segments into parts of about `words` words, cutting only between segments."""
    words = words or CHUNK_WORDS
    parts, current, count = [], [], 0
    for item in segments:
        size = len(item['text'].split())
        if current and count + size > words:
            parts.append(current)
            current, count = [], 0
        current.append(item)
        count += size
    if current:
        parts.append(current)
    return parts


def transcribe(path, on_progress=lambda fraction: None):
    """Audio file -> ([{'start','end','text'}], duration seconds). The model lock is taken per segment, not for the whole file,
    so the voice assistant keeps answering while a long recording is processed."""
    if not voice.stt_available():
        raise RuntimeError('Speech recognition is not installed. Run: pip install faster-whisper')
    with voice._stt_lock:
        generator, info = voice._load_stt().transcribe(str(path), beam_size=1, vad_filter=True, condition_on_previous_text=False)
    duration = float(getattr(info, 'duration', 0) or 0)
    if duration > MAX_SECONDS:
        raise ValueError(f'Recordings can be at most {MAX_SECONDS // 3600} hours long')
    segments, iterator = [], iter(generator)
    while True:
        with voice._stt_lock:
            item = next(iterator, None)
        if item is None:
            break
        text = str(item.text).strip()
        if text:
            segments.append({'start': float(item.start), 'end': float(item.end), 'text': text})
        if duration:
            on_progress(min(1.0, float(item.end) / duration))
    return segments, duration


def parse_result(reply):
    text = str(reply or '')
    start, end = text.find('{'), text.rfind('}')
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


_NOTES = ('You take notes from one part of a transcript. Reply with short bullet points, one per line, each starting with the [m:ss] '
          'timestamp of the transcript line it comes from. Use only what the transcript says. Never guess or add anything.')
_MEETING = ('From these notes write the minutes. Reply with one JSON object and nothing else: {"summary": "5-8 sentences", '
            '"decisions": [{"text": "...", "at": "m:ss"}], "action_items": [{"text": "...", "owner": "name or empty", "at": "m:ss"}]}. '
            'Use only what the notes say, keep their timestamps, and leave a list empty when nothing fits.')
_LECTURE = ('From these notes write a study summary. Reply with one JSON object and nothing else: {"summary": "5-8 sentences", '
            '"outline": [{"title": "section title", "points": ["key point"], "at": "m:ss"}]}. Use only what the notes say '
            'and keep their timestamps.')


def _lines(part):
    return '\n'.join(f"[{stamp(item['start'])}] {item['text']}" for item in part)


def _items(value, keys):
    out = []
    for entry in value if isinstance(value, list) else []:
        if isinstance(entry, dict) and str(entry.get('text') or entry.get('title') or '').strip():
            out.append({key: ([str(point) for point in entry.get(key, [])] if key == 'points' else str(entry.get(key, '')).strip()) for key in keys})
    return out


def _final(kind, notes):
    system = _MEETING if kind == 'meeting' else _LECTURE
    reply = ''
    for _ in range(2):
        reply = llm.chat([{'role': 'system', 'content': system}, {'role': 'user', 'content': notes}], timeout=300, max_tokens=1500, background=True)
        data = parse_result(reply)
        if data and str(data.get('summary', '')).strip():
            result = {'kind': kind, 'summary': str(data['summary']).strip(), 'partial': False}
            if kind == 'meeting':
                result['decisions'] = _items(data.get('decisions'), ('text', 'at'))
                result['action_items'] = _items(data.get('action_items'), ('text', 'owner', 'at'))
            else:
                result['outline'] = _items(data.get('outline'), ('title', 'points', 'at'))
            return result
    return {'kind': kind, 'summary': str(reply).strip(), 'partial': True}


def run_job(job):
    """The whole pipeline for one recording. BackgroundInterrupted propagates so the job queue requeues; the saved transcript is reused."""
    try:
        recording_id = int(json.loads(job.get('result') or '{}')['recording_id'])
    except (KeyError, TypeError, ValueError):
        raise ValueError('Recording job has no recording id')
    row = get(recording_id)
    path = audio_path(recording_id)
    if not row or not path:
        set_status(recording_id, 'failed', error='The audio file is missing')
        return
    try:
        if not row['transcript_json']:
            set_status(recording_id, 'transcribing', 0)
            segments, duration = transcribe(path, lambda fraction: set_status(recording_id, 'transcribing', round(fraction * 0.5, 3)))
            if duration > MAX_SECONDS:
                raise ValueError(f'Recordings can be at most {MAX_SECONDS // 3600} hours long')
            if not segments:
                raise ValueError('No speech found in this recording')
            db.execute('UPDATE recordings SET transcript_json=?,duration_s=?,updated_at=? WHERE id=?',
                       (json.dumps({'segments': segments, 'duration': duration}, ensure_ascii=False), duration, db.now(), recording_id))
            row = get(recording_id)
        segments = json.loads(row['transcript_json'])['segments']
        parts = chunks(segments)
        set_status(recording_id, 'summarizing', 0.5)
        kind = row['kind']
        if kind == 'auto':
            reply = llm.chat([{'role': 'system', 'content': 'Is this transcript a meeting (several people deciding things) or a lecture (one person teaching)? '
                               'Reply with {"kind": "meeting"} or {"kind": "lecture"} only.'}, {'role': 'user', 'content': _lines(parts[0])[:6000]}],
                             timeout=120, max_tokens=40, background=True)
            kind = 'meeting' if (parse_result(reply) or {}).get('kind') == 'meeting' else 'lecture'
        notes = []
        for number, part in enumerate(parts, 1):
            notes.append(llm.chat([{'role': 'system', 'content': _NOTES}, {'role': 'user', 'content': _lines(part)}], timeout=300, max_tokens=900, background=True).strip())
            set_status(recording_id, 'summarizing', round(0.5 + 0.4 * number / len(parts), 3))
        result = _final(kind, '\n'.join(notes))
        db.execute("UPDATE recordings SET result_json=?,kind=?,status='done',progress=1,error='',updated_at=? WHERE id=?",
                   (json.dumps(result, ensure_ascii=False), kind, db.now(), recording_id))
        events.publish('recording.ready', f"Recording ready: {row['title']}", result['summary'][:240], 'success', {'recording_id': recording_id})
    except llm.BackgroundInterrupted:
        raise
    except Exception as exc:
        set_status(recording_id, 'failed', error=str(exc)[:500])


# ---- what the HTTP routes need ------------------------------------------------------------------------------------------

def view(recording_id):
    """One recording for the page: the row without raw JSON, with the parsed result and a transcript carrying m:ss stamps."""
    row = get(recording_id)
    if not row:
        raise ValueError('Recording not found')
    transcript = json.loads(row.pop('transcript_json') or '{}').get('segments', [])
    result = json.loads(row.pop('result_json') or 'null')
    row['transcript'] = [{'at': stamp(item['start']), 'start': item['start'], 'text': item['text']} for item in transcript]
    row['result'] = result
    return row


def upload_from_http(handler):
    """Shared by the dashboard and phone endpoints: ?name=&title=&kind= and a raw body. Returns (json, status)."""
    from urllib.parse import parse_qs, urlparse
    query = parse_qs(urlparse(handler.path).query)
    try:
        length = int(handler.headers.get('Content-Length', '0'))
    except ValueError:
        length = 0
    kind = (query.get('kind') or ['auto'])[0]
    try:
        if kind not in ('auto', 'meeting', 'lecture'):
            raise ValueError('kind must be auto, meeting or lecture')
        rid = save_upload(handler.rfile, length, (query.get('name') or [''])[0], (query.get('title') or [''])[0], kind)
    except ValueError as exc:
        return {'error': str(exc)}, 413 if length > MAX_BYTES else 400
    return {'id': rid}, 200


def plan_item(recording_id, index):
    """Turn one action item into a planner task."""
    from . import planner
    row = view(recording_id)
    items = (row['result'] or {}).get('action_items') or []
    if not isinstance(index, int) or not 0 <= index < len(items):
        raise ValueError('Action item not found')
    item = items[index]
    task = planner.create_task(item['text'], f"From recording: {row['title']} at {item.get('at') or '0:00'}")
    return task['id'] if isinstance(task, dict) else task
