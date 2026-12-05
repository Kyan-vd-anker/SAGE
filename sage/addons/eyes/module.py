"""Eyes module: the tools for the webcam awareness in sage/eyes.py. Nothing here returns image data."""
import time

from sage import config, eyes


def _quiet(args):
    minutes = int(args.get('minutes') or 60) if str(args.get('minutes') or '60').isdigit() else 60
    if args.get('learning'):
        minutes = max(60, minutes)      # "I'm learning" means: not a word for at least an hour
    until = eyes.be_quiet(minutes)
    return f'Okay, I will stay quiet and not look at the camera until {time.strftime("%H:%M", time.localtime(until))}.'


def _end_quiet(args):
    eyes.end_quiet()
    return 'Okay, I am back to watching and speaking up when something matters.'


def _learn_face(args):
    if not config.EYES:
        return 'The camera is off. Set SAGE_EYES=1 and restart Sage first.'
    frames = []
    for _ in range(8):
        with eyes._lock:
            frame = eyes._state['frame']
        if frame is not None:
            frames.append(frame.copy())
        time.sleep(0.5)
    try:
        used = eyes.enroll_face(frames)
    except (ValueError, ImportError) as exc:
        return f'I could not learn your face: {exc}'
    return f'Done. I learned your face from {used} frames. It stays on this computer; I never store pictures.'


def _forget_face(args):
    eyes.forget_face()
    return 'I forgot your face.'


def _switch(args, on):
    if on:
        config.EYES = True
        return 'Looking again.' if eyes.start() else 'The camera is already on, or OpenCV is not installed.'
    eyes.stop()
    config.EYES = False
    return 'Okay, I stopped looking.'


def _what_do_you_see(args):
    return eyes.look_now(args.get('question') or '')


def _status_route(q):
    return eyes.status()


def register(api):
    api.tool('be_quiet', 'Stop commenting, asking questions and looking at the camera for a while. Use when the user says they are learning, busy or want quiet. Set learning=true when they say "I am learning": that is at least an hour.',
             {"type": "object", "properties": {"minutes": {"type": "integer", "minimum": 1, "maximum": 720}, "learning": {"type": "boolean"}}},
             _quiet, keywords=("i'm learning", 'i am learning', 'im learning', 'do not disturb', "don't disturb", 'be quiet for', 'stay quiet', 'leave me alone for'))
    api.tool('end_quiet', 'End quiet mode so Sage may comment and look again.', {"type": "object", "properties": {}}, _end_quiet,
             keywords=('you can talk again', 'end quiet', 'stop being quiet'))
    api.tool('learn_my_face', 'Learn the owner\'s face from the webcam so Sage knows when they are in the room. The owner must sit alone in front of the camera.',
             {"type": "object", "properties": {}}, _learn_face, keywords=('learn my face', 'remember my face'), permission='confirm')
    api.tool('forget_my_face', 'Delete the stored face template.', {"type": "object", "properties": {}}, _forget_face,
             keywords=('forget my face',), permission='confirm')
    api.tool('eyes_off', 'Turn the camera off.', {"type": "object", "properties": {}}, lambda args: _switch(args, False),
             keywords=('stop looking', 'camera off', 'turn the camera off'))
    api.tool('eyes_on', 'Turn the camera on.', {"type": "object", "properties": {}}, lambda args: _switch(args, True),
             keywords=('start looking', 'camera on', 'turn the camera on'))
    api.tool('what_do_you_see', 'Look at the camera once and describe what is on the desk and what the user is doing, or answer a question about it.',
             {"type": "object", "properties": {"question": {"type": "string"}}}, _what_do_you_see,
             keywords=('what do you see', 'does this look right', 'look at this', 'can you see'))
    api.route('GET', '/api/eyes/status', _status_route)
