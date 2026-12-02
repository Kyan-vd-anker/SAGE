"""Is this Kyan's voice? A small speaker-embedding model (ONNX) turns audio into a vector; the voice you enrolled is the mean of a few of them.

Everything here fails open: no model file, no enrolled voice, or any error means "yes, answer", because being ignored is worse than answering.
Enrol with `python -m sage.voiceprint enroll`, or say "learn my voice" to the speaker, then give five sentences."""
import json
import math
import os
import sys
import threading
import time

from . import config, db, memory

SAMPLES = 5
ENROLL_SECONDS = 300      # an unfinished enrolment is dropped (and its audio deleted) after this long
_lock = threading.Lock()
_warned = False
_session = None


def _path():
    return config.DATA / 'voiceprint.json'


def _fbank(pcm):
    """80-band log-mel features, 25 ms frames every 10 ms, mean-normalised: the input most speaker models (WeSpeaker/ECAPA style) expect."""
    import numpy as np
    wave = np.frombuffer(pcm[:len(pcm) // 2 * 2], dtype='<i2').astype(np.float32)
    frame, hop, bins, rate = 400, 160, 80, 16000
    if len(wave) < frame:
        raise RuntimeError('Audio too short for a voiceprint')
    count = 1 + (len(wave) - frame) // hop
    index = np.arange(frame)[None, :] + hop * np.arange(count)[:, None]
    frames = wave[index] * np.hamming(frame).astype(np.float32)
    power = np.abs(np.fft.rfft(frames, n=512)) ** 2
    mel_edges = 700 * (10 ** (np.linspace(0, 2595 * math.log10(1 + (rate / 2) / 700), bins + 2) / 2595) - 1)
    freqs = np.linspace(0, rate / 2, power.shape[1])
    bank = np.zeros((bins, power.shape[1]), dtype=np.float32)
    for i in range(bins):
        lo, mid, hi = mel_edges[i], mel_edges[i + 1], mel_edges[i + 2]
        bank[i] = np.clip(np.minimum((freqs - lo) / (mid - lo), (hi - freqs) / (hi - mid)), 0, None)
    feats = np.log(np.maximum(power @ bank.T, 1e-6))
    return (feats - feats.mean(axis=0, keepdims=True)).astype(np.float32)


def embed(pcm):
    """16 kHz mono s16le PCM -> embedding vector. Raises RuntimeError when no usable model is configured."""
    global _session
    if not config.VOICEPRINT_MODEL:
        raise RuntimeError('SAGE_VOICEPRINT_MODEL is not set')
    try:
        if _session is None:
            import onnxruntime
            _session = onnxruntime.InferenceSession(config.VOICEPRINT_MODEL, providers=['CPUExecutionProvider'])
        feats = _fbank(pcm)[None, :, :]
        out = _session.run(None, {_session.get_inputs()[0].name: feats})[0]
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f'Voiceprint model failed: {exc}') from exc
    return [float(x) for x in out.reshape(-1)]


def _unit(vector):
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


def enrolled():
    return _path().exists()


def enroll(samples):
    vectors = [_unit(embed(sample)) for sample in samples]
    if not vectors:
        raise ValueError('No samples to enrol')
    mean = _unit([sum(column) / len(vectors) for column in zip(*vectors)])
    _path().parent.mkdir(parents=True, exist_ok=True)
    _path().write_text(json.dumps(mean), encoding='utf-8')


def _samples_dir():
    return config.DATA / 'voiceprint-samples'


def samples_left():
    value = memory._setting('voiceprint_enroll_left', '')
    left = int(value) if value.isdigit() else 0
    if left and time.time() > float(memory._setting('voiceprint_enroll_until', '0') or 0):
        cancel_enrollment()
        return 0
    return left


def enrolling():
    return samples_left() > 0


def start_enrollment(count=SAMPLES):
    """The next `count` things said (in English) become voiceprint samples instead of questions for Sage."""
    if not config.VOICEPRINT_MODEL or not os.path.isfile(config.VOICEPRINT_MODEL):
        raise RuntimeError('SAGE_VOICEPRINT_MODEL does not point to a model file')
    cancel_enrollment()
    _samples_dir().mkdir(parents=True, exist_ok=True)
    memory._set_setting('voiceprint_enroll_until', str(time.time() + ENROLL_SECONDS))
    memory._set_setting('voiceprint_enroll_left', str(int(count)))


def cancel_enrollment():
    memory._set_setting('voiceprint_enroll_left', '0')
    for old in _samples_dir().glob('*.pcm') if _samples_dir().exists() else []:
        old.unlink()


def add_sample(pcm):
    """Keep one sentence; returns how many are still needed. The last one builds and saves the voiceprint."""
    with _lock:
        left = samples_left()
        if left <= 0:
            raise ValueError('Not enrolling')
        _samples_dir().mkdir(parents=True, exist_ok=True)
        (_samples_dir() / f'{left}.pcm').write_bytes(pcm)
        left -= 1
        memory._set_setting('voiceprint_enroll_left', str(left))
        if left == 0:
            try:
                enroll([path.read_bytes() for path in sorted(_samples_dir().glob('*.pcm'))])
            finally:
                cancel_enrollment()
        return left


def score(pcm):
    """Cosine similarity to the enrolled voice, or None when it cannot be told (not enrolled, no model, error)."""
    try:
        reference = json.loads(_path().read_text(encoding='utf-8'))
        return sum(a * b for a, b in zip(_unit(embed(pcm)), reference))
    except (OSError, ValueError):
        return None
    except RuntimeError as exc:
        global _warned
        if not _warned:
            _warned = True
            print(f'Sage voiceprint: voice check is off ({exc})', file=sys.stderr)
        return None


def matches(pcm):
    value = score(pcm)
    return value is None or value >= config.VOICEPRINT_MIN


if __name__ == '__main__':
    if sys.argv[1:] == ['enroll']:
        db.init()
        try:
            start_enrollment()
        except RuntimeError as exc:
            sys.exit(f'Cannot enrol: {exc}')
        print(f'Enrolling: now say {SAMPLES} sentences to the speaker (start the first with the wake word), one at a time.')
    else:
        print('usage: python -m sage.voiceprint enroll')
