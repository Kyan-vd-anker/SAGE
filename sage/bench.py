"""Workshop log entries, shared by the Workshop page and the "log it" voice/chat command."""
import re

from . import config, db, recall

_MEASURE = re.compile(r'\d+(?:[.,]\d+)?\s?(?:mm|cm|m|kg|g|mg|ml|l|mv|v|ma|a|mohm|kohm|ohm|ω|°c|°|n|nm|psi|bar|hz|khz|rpm|%)(?![a-z])', re.I)


def measurements_in(note):
    """The numbers-with-units in a note ("4.2 mm", "12 V"), so a spoken log also fills the Measurements field."""
    return ', '.join(m.group(0) for m in _MEASURE.finditer(note))[:4000]


def log(note, project_id=None, measurements='', image_name=''):
    """Insert the entry and write its vault note. Callers validate project_id and image_name."""
    entry_id = db.execute('INSERT INTO workshop_entries(project_id,note,measurements,image_name,created_at) VALUES(?,?,?,?,?)',
                          (project_id, note, measurements, image_name, db.now()))
    project = db.rows('SELECT name FROM projects WHERE id=?', (project_id,)) if project_id else []
    parts = [f'# Workshop entry {entry_id}', f'\n{note}']
    if project:
        parts.append(f"\nProject: [[Project {project_id}]] — {project[0]['name']}")
    if measurements:
        parts.append('\n## Measurements\n' + measurements)
    if image_name:
        parts.append(f'\n![Workshop photo](../engineering/photos/{image_name})')
    (config.VAULT / f'Workshop Entry {entry_id}.md').write_text('\n'.join(parts) + '\n', encoding='utf-8')
    recall.surface(note)
    return entry_id
