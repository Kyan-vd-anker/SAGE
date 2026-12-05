"""Eyes: a USB webcam on the Sage PC gives cheap, constant OpenCV awareness (who is there, whether they are busy)
and a few rationed looks by the local vision model. Frames live only in memory: nothing is written to disk or sent
anywhere. Off unless SAGE_EYES=1."""
import json
import re
import time
from collections import deque

from . import config, db

DEBOUNCE = 3          # samples in a row before presence changes
ACTIVE_AFTER = 20     # seconds of sustained motion before it counts as an activity
PAUSE_AFTER = 10      # seconds of stillness inside an activity = a natural pause
END_AFTER = 120       # seconds of stillness or absence that end an activity
MOTION_MIN = 0.02     # fraction of changed pixels that counts as movement
MOTION_GAP = 3        # a still gap this short does not restart the "sustained motion" clock
LOOK_SPACING = 600    # seconds between automatic looks at a pause
COMMENT_SPACING = 300  # seconds between spoken comments
MIN_CONFIDENCE = 0.6


class Tracker:
    """Pure state machine: faces ('owner'/'other' per face) and a motion fraction in, presence/activity and events out."""

    def __init__(self):
        self._samples = deque(maxlen=DEBOUNCE)
        self.presence = 'nobody'
        self.activity = 'away'
        self._moving_since = None
        self._last_motion = None
        self._still_since = None
        self._absent_since = None

    def update(self, now, faces, motion):
        events = []
        raw = 'other' if 'other' in faces else 'owner' if 'owner' in faces else 'nobody'
        self._samples.append(raw)
        if len(self._samples) == DEBOUNCE and len(set(self._samples)) == 1:
            self.presence = raw
        if self.presence == 'owner' and 'other' in self._samples:
            self.presence = 'other'      # a second face seen even once recently: do not trust the borderline-voice rule
        moving = motion >= MOTION_MIN
        if moving:
            if self._last_motion is None or now - self._last_motion > MOTION_GAP:
                self._moving_since = now
            self._last_motion = now
            self._still_since = None
        elif self._still_since is None:
            self._still_since = now
        if self.presence == 'nobody':
            if self._absent_since is None:
                self._absent_since = now
        else:
            self._absent_since = None
        busy = self.activity in ('active', 'paused')
        if not busy:
            if self.presence != 'nobody' and moving and self._moving_since is not None and now - self._moving_since >= ACTIVE_AFTER:
                self.activity = 'active'
                events.append('activity_started')
            else:
                self.activity = 'present' if self.presence != 'nobody' else 'away'
            return events
        still_for = now - self._still_since if self._still_since is not None else 0
        gone_for = now - self._absent_since if self._absent_since is not None else 0
        if max(still_for, gone_for) >= END_AFTER:
            self.activity = 'present' if self.presence != 'nobody' else 'away'
            self._moving_since = None
            events.append('ended')
        elif self.activity == 'active' and still_for >= PAUSE_AFTER:
            self.activity = 'paused'
            events.append('paused')
        elif self.activity == 'paused' and moving and self._moving_since is not None and now - self._moving_since >= ACTIVE_AFTER:
            self.activity = 'active'
        return events


# ------------------------------------------------------------------ quiet mode (saved, so it survives a restart)

def _setting(key, default=''):
    rows = db.rows('SELECT value FROM settings WHERE key=?', (key,))
    return rows[0]['value'] if rows else default


def _set_setting(key, value):
    db.execute('INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES(?,?,?)', (key, str(value), db.now()))


def be_quiet(minutes=60, now=None):
    """No comments, questions or vision looks for this long (at least 1 minute). Returns when it ends."""
    until = (time.time() if now is None else now) + max(1, int(minutes)) * 60
    _set_setting('eyes_quiet_until', until)
    return until


def end_quiet():
    _set_setting('eyes_quiet_until', 0)


def quiet_until():
    try:
        return float(_setting('eyes_quiet_until', '0'))
    except ValueError:
        return 0.0


def is_quiet(now=None):
    return quiet_until() > (time.time() if now is None else now)


# ------------------------------------------------------------------ rationing the vision model

class Looks:
    """When the vision model may look at the camera on its own. A direct question from the user never goes through here."""

    def __init__(self):
        self.times = deque(maxlen=64)
        self.last_pause_look = 0.0

    def may_look(self, now, kind, idle=None):
        if is_quiet(now):
            return False
        if idle is None:
            from . import jobs
            idle = jobs.is_idle()
        if not idle:
            return False
        if sum(1 for t in self.times if now - t < 3600) >= config.EYES_LOOKS_PER_HOUR:
            return False
        if kind == 'pause' and now - self.last_pause_look < LOOK_SPACING:
            return False
        return True

    def record_look(self, now, kind='start'):
        self.times.append(now)
        if kind == 'pause':
            self.last_pause_look = now


def parse_look(raw):
    """The vision model's answer as {label, issue, idea, question, confidence}, or None when unusable or not confident."""
    text = re.sub(r'(?is)<think>.*?</think>', '', str(raw or ''))
    candidates = [m.group(1) for m in re.finditer(r'(?s)```(?:json)?\s*(.*?)```', text)]
    start, end = text.find('{'), text.rfind('}')
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except ValueError:
            continue
        if not isinstance(data, dict):
            continue
        try:
            confidence = float(data.get('confidence', 0))
        except (TypeError, ValueError):
            confidence = 0.0
        if confidence < MIN_CONFIDENCE:
            return None
        clean = {k: ' '.join(str(data.get(k) or '').split())[:400] for k in ('label', 'issue', 'idea', 'question')}
        clean['confidence'] = confidence
        return clean
    return None


# ------------------------------------------------------------------ OpenCV: capture, motion, faces

FACE_MIN = 0.363      # SFace's own cosine threshold for "same person"
ENROLL_MIN_FRAMES = 3
FRAME_WIDTH = 640
MODEL_FILES = {
    'face_detection_yunet_2023mar.onnx': 'https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx',
    'face_recognition_sface_2021dec.onnx': 'https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx',
}


def motion_energy(prev, cur):
    """Fraction of pixels that changed noticeably between two frames (0..1). Plain numpy: no blur, so sensor noise is handled by the threshold."""
    import numpy as np
    if prev is None or prev.shape != cur.shape:
        return 0.0
    a = prev.mean(axis=2) if prev.ndim == 3 else prev
    b = cur.mean(axis=2) if cur.ndim == 3 else cur
    return float((np.abs(a.astype('float32') - b.astype('float32')) > 25).mean())


def _cosine(a, b):
    import numpy as np
    a, b = np.asarray(a, dtype='float32').ravel(), np.asarray(b, dtype='float32').ravel()
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    return float(a @ b) / denom if denom else 0.0


def ensure_models():
    """Download the two small face models once. False when that is not possible (offline); drop the files into SAGE_EYES_MODELS by hand then."""
    import urllib.request
    config.EYES_MODELS.mkdir(parents=True, exist_ok=True)
    for name, url in MODEL_FILES.items():
        target = config.EYES_MODELS / name
        if target.exists() and target.stat().st_size > 10_000:
            continue
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Sage'}), timeout=60) as response:
                data = response.read(60_000_000)
            if len(data) < 10_000:
                return False
            target.write_bytes(data)
        except (OSError, ValueError):
            return False
    return True


_models = {}
_models_retry = [0.0]


def features(frame):
    """One SFace feature vector per face in the frame (empty when no models or no faces)."""
    import cv2
    if not _models:
        if time.time() < _models_retry[0] or not ensure_models():
            _models_retry[0] = max(_models_retry[0], time.time() + 300)      # offline: try again in 5 minutes, not every frame
            return []
        _models['det'] = cv2.FaceDetectorYN.create(str(config.EYES_MODELS / 'face_detection_yunet_2023mar.onnx'), '', (320, 320))
        _models['rec'] = cv2.FaceRecognizerSF.create(str(config.EYES_MODELS / 'face_recognition_sface_2021dec.onnx'), '')
    height, width = frame.shape[:2]
    _models['det'].setInputSize((width, height))
    _, found = _models['det'].detect(frame)
    out = []
    for face in (found if found is not None else []):
        out.append(_models['rec'].feature(_models['rec'].alignCrop(frame, face)).ravel())
    return out


def face_enrolled():
    return bool(_setting('eyes_face', ''))


def forget_face():
    _set_setting('eyes_face', '')


def enroll_face(frames):
    """Store the owner's face template from frames that each show exactly one face. Returns how many frames were used."""
    import numpy as np
    vectors = []
    for frame in frames:
        found = features(frame)
        if len(found) == 1:
            vectors.append(found[0])
    if len(vectors) < ENROLL_MIN_FRAMES:
        raise ValueError(f'I need to see exactly one face in at least {ENROLL_MIN_FRAMES} frames. Sit in front of the camera and try again.')
    mean = np.mean(np.asarray(vectors, dtype='float32'), axis=0)
    _set_setting('eyes_face', json.dumps([round(float(v), 6) for v in mean]))
    return len(vectors)


def classify(frame):
    """'owner' or 'other' for every face in the frame. Without an enrolled face every face is 'other'."""
    found = features(frame)
    template = _setting('eyes_face', '')
    try:
        template = json.loads(template) if template else None
    except ValueError:
        template = None
    return ['owner' if template and _cosine(vector, template) >= FACE_MIN else 'other' for vector in found]


# ------------------------------------------------------------------ the capture loop

import threading

_lock = threading.Lock()
_stop = threading.Event()
_thread = None
_tracker = Tracker()
_looks = Looks()
_state = {'camera': 'off', 'frame': None, 'frame_at': 0.0, 'prev': None, 'log': ''}


def _resize(frame):
    import cv2
    height, width = frame.shape[:2]
    if width <= FRAME_WIDTH:
        return frame
    return cv2.resize(frame, (FRAME_WIDTH, int(height * FRAME_WIDTH / width)))


def process(frame, now):
    """One sample: update motion, faces and the tracker; returns the tracker's events. Only the latest frame is kept, in memory."""
    with _lock:
        motion = motion_energy(_state['prev'], frame)
        _state['prev'], _state['frame'], _state['frame_at'] = frame, frame, now
    try:
        faces = classify(frame)
    except Exception as exc:      # a face-model failure must not stop the loop
        _state['log'] = f'face check failed: {exc}'[:200]
        faces = []
    with _lock:
        return _tracker.update(now, faces, motion)


def presence(now=None):
    """'owner', 'other', 'nobody', or 'unknown' when the camera is off, failing or stale: callers then behave as if eyes were off."""
    now = time.time() if now is None else now
    if not config.EYES or _state['camera'] != 'ok' or now - _state['frame_at'] > 10:
        return 'unknown'
    return _tracker.presence


def latest_jpeg():
    """The newest frame as JPEG bytes, encoded in memory for a vision look; never stored."""
    import cv2
    with _lock:
        frame = _state['frame']
    if frame is None:
        return None
    ok, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return buffer.tobytes() if ok else None


def status():
    return {'enabled': config.EYES, 'camera': _state['camera'], 'presence': presence(), 'activity': _tracker.activity,
            'quiet_until': quiet_until() if is_quiet() else 0, 'face_enrolled': face_enrolled(),
            'looks_last_hour': sum(1 for t in _looks.times if time.time() - t < 3600), 'note': _state['log']}


def _open_camera():
    import cv2
    camera = cv2.VideoCapture(config.CAMERA_INDEX)
    if not camera.isOpened():
        camera.release()
        return None
    return camera


def run(open_camera=None, interval=0.5, retry=30):
    """The capture loop (a daemon thread in production). A missing camera is reported and retried, never raised."""
    open_camera = open_camera or _open_camera
    camera = None
    while not _stop.is_set():
        try:
            if camera is None:
                camera = open_camera()
                if camera is None:
                    _state['camera'] = 'no camera'
                    _stop.wait(retry)
                    continue
            ok, frame = camera.read()
            if not ok or frame is None:
                _state['camera'] = 'no camera'
                camera.release()
                camera = None
                _stop.wait(retry)
                continue
            _state['camera'] = 'ok'
            now = time.time()
            events = process(_resize(frame), now)
            if events:
                on_events(events, now)
        except Exception as exc:      # keep watching whatever happens
            _state['log'] = str(exc)[:200]
        _stop.wait(interval)
    if camera is not None:
        camera.release()
    _state['camera'] = 'off'


# ------------------------------------------------------------------ the rare looks, comments and notes

LOOK_SYSTEM = ('You are looking at one photo from a webcam over a hobby electronics workshop desk. Reply with ONE JSON object only: '
               '{"label": "soldering|sketching|assembling|other", "issue": "what looks wrong or unsafe, or empty", '
               '"idea": "one short idea if something is being sketched or designed, or empty", '
               '"question": "one short question you would ask to understand what the person is doing, or empty", "confidence": 0 to 1}. '
               'Report an issue only if you can actually see it; when unsure leave it empty and lower the confidence. Never identify anyone.')

DIRECT_SYSTEM = 'You are looking at one photo from a webcam over a hobby electronics workshop desk. Answer the question briefly and plainly. Never identify anyone.'

_act = {'label': '', 'started': 0.0, 'asked': False, 'last_comment': 0.0, 'notes': []}
_look_busy = threading.Lock()


def _ask_model(question, system=None):
    import base64
    from . import llm
    jpeg = latest_jpeg()
    if jpeg is None:
        return None
    return llm.describe_image(question, base64.b64encode(jpeg).decode('ascii'), timeout=120, system_prompt=system or LOOK_SYSTEM)


def deliver(text):
    """Tell the owner: through the speaker when only they are in the room, otherwise as a Telegram message."""
    if presence() == 'owner':
        from . import voice
        voice.announce(text)
    else:
        from . import telegram
        telegram.notify_text(text)


def _comment(result, now):
    """What, if anything, to say about a look. At most one thing, one question per activity, never while quiet or too soon after the last comment."""
    if is_quiet(now) or now - _act['last_comment'] < COMMENT_SPACING:
        return
    text = result['issue'] or result['idea']
    if not text and result['question'] and not _act['asked']:
        text, _act['asked'] = result['question'], True
    if text:
        _act['last_comment'] = now
        _act['notes'].append(text[:200])
        deliver(text)


def _do_look(kind, now):
    try:
        label = _act['label'] or 'something'
        question = 'What is the person doing?' if kind == 'start' else f'The person is {label}. Does anything look wrong? If they are sketching or designing, give one idea.'
        result = parse_look(_ask_model(question))
        if not result:
            return
        if kind == 'start':
            _act['label'] = result['label'] or _act['label']
        else:
            _comment(result, now)
    except Exception as exc:      # a failed look is not retried until the next allowed one
        _state['log'] = f'look failed: {exc}'[:200]
    finally:
        _look_busy.release()


def _look_async(kind, now):
    if not _looks.may_look(now, kind) or not _look_busy.acquire(False):
        return False
    _looks.record_look(now, kind)      # counted before it runs, so a failing model is never hammered
    try:
        threading.Thread(target=_do_look, args=(kind, now), daemon=True, name='sage-eyes-look').start()
    except Exception:
        _look_busy.release()
        return False
    return True


def _finish_activity(now):
    label, minutes, notes = _act['label'], max(1, round((now - _act['started']) / 60)), list(_act['notes'])
    _act.update(label='', started=0.0, asked=False, last_comment=0.0, notes=[])
    if not label or is_quiet(now):
        return
    from . import memory
    memory.save(f'Observed {label} for about {minutes} minutes.' + (' Sage said: ' + '; '.join(notes) if notes else ''),
                kind='observation', source='camera', confidence=0.5)


def on_events(events, now):
    for event in events:
        if event == 'activity_started':
            _act.update(label='', started=now, asked=False, notes=[])
            _look_async('start', now)
        elif event == 'paused':
            _look_async('pause', now)
        elif event == 'ended':
            _finish_activity(now)


def look_now(question):
    """A direct question ('what do you see?'): ignores the rationing and quiet mode, because the user asked."""
    try:
        answer = _ask_model(str(question or 'Describe what is on the desk and what the person is doing.')[:300], DIRECT_SYSTEM)
    except Exception as exc:
        return f'I could not look just now: {exc}'
    return answer.strip() if answer else "I can't see anything: the camera is off or not connected."


def start():
    global _thread
    if _thread and _thread.is_alive() and _stop.is_set():
        _thread.join(5)      # a stop just before: let the old loop finish so a quick off/on is not lost
    if not config.EYES or (_thread and _thread.is_alive()):
        return False
    try:
        import cv2  # noqa: F401
    except ImportError:
        _state['log'] = 'opencv-python-headless is not installed'
        return False
    _stop.clear()
    _thread = threading.Thread(target=run, daemon=True, name='sage-eyes')
    _thread.start()
    return True


def stop():
    _stop.set()
