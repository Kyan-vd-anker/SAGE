"""Speculative acknowledgement for the speaker: a short "one moment" line spoken while the slow lane is still working.

Sage answers a spoken request with the deep or reasoning model, which can take many seconds on a CPU before the first
word. If nothing is ready after ACK_DELAY seconds, converse_live() speaks one of these lines so the room is not silent,
and the real answer follows as soon as it exists. The line is canned (no model call): loading the fast model next to the
deep one would slow the real answer down, and a drafted answer that the deep lane then contradicts would be worse than silence.

SAGE_SPECULATIVE_ACK=1 turns it on (it is off by default); it applies to the speaker only (the streaming voice path), never to dashboard chat or the phone."""
from . import config, llm

ACK_DELAY = 0.9          # seconds to wait for a first sentence before acknowledging
MIN_WORDS = 3            # one-word replies ("thanks", "yes") are answered at once

_LINES = {
    'deep': {'en': ('Let me look into that.', 'One moment, working on it.', 'Okay, give me a second.'),
             'nl': ('Momentje, ik kijk ernaar.', 'Ik ben ermee bezig.', 'Even geduld, ik werk eraan.')},
    'reasoning': {'en': ('Let me think that through.', 'Good question, thinking it over.', 'Give me a moment to think.'),
                  'nl': ('Laat me even nadenken.', 'Goede vraag, ik denk erover na.', 'Een momentje, ik denk even na.')},
}


def lane(text):
    """The lane voice requests take. Voice always runs with tools, so this is deep unless the wording asks for reasoning."""
    return llm.lane_for_request(text, use_tools=True)


def pick(text, lang='en'):
    """-> the line to speak, or None when this request needs no acknowledgement."""
    if not config.SPECULATIVE_ACK:
        return None
    text = str(text or '').strip()
    if len(text.split()) < MIN_WORDS or text.startswith('/'):
        return None
    options = _LINES.get(lane(text))
    if not options:
        return None
    lines = options.get('nl' if lang == 'nl' else 'en')
    return lines[sum(map(ord, text)) % len(lines)]
