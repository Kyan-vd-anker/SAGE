"""Recordings: a phone recording is streamed to disk, transcribed, summarized in several passes and shown on the Recordings page.
This file holds storage and the upload; the transcribe-and-summarize pipeline is further down."""
import json
import re
from pathlib import Path

from . import config, db, jobs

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
