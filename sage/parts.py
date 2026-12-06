"""Parts awareness: what is in stock, what is running low, and what a project's BOM is short of.
Used by the parts-status route, the "do I have ..." chat commands and the low-stock nudge."""
import csv
import re

from . import config, db


def _num(value):
    return f'{value:g}'


def find(query, limit=5):
    """Inventory items whose name, part number, description or location contain every word of the query."""
    words = [w for w in re.findall(r'[a-z0-9.\-]+', query.lower()) if w]
    if not words:
        return []
    rows = db.rows("SELECT name,part_number,description,location,quantity,unit,reorder_level FROM inventory_items ORDER BY name")
    hits = [r for r in rows if all(w in ' '.join((r['name'], r['part_number'], r['description'], r['location'])).lower() for w in words)]
    return hits[:limit]


def low_stock():
    return db.rows('SELECT id,name,quantity,unit,reorder_level,location FROM inventory_items WHERE reorder_level>0 AND quantity<=reorder_level ORDER BY name')


def describe(item):
    where = f" in {item['location']}" if item['location'] else ''
    return f"{_num(item['quantity'])} {item['unit']} of {item['name']}{where}"


def status(pid):
    """Each BOM line of the project (CSV/.bom assets) against the stock on hand."""
    required = []
    for asset in db.rows("SELECT * FROM engineering_assets WHERE project_id=? AND extension IN ('.csv','.bom')", (pid,)):
        root = (config.DATA / 'engineering' / 'assets').resolve()
        file = (root / asset['stored_name']).resolve()
        try:
            file.relative_to(root)
        except ValueError:
            continue
        if not file.is_file():
            continue
        try:
            with file.open(encoding='utf-8-sig', newline='') as stream:
                for row in csv.DictReader(stream):
                    lower = {str(k or '').strip().lower(): str(v or '').strip() for k, v in row.items()}
                    part = lower.get('part number') or lower.get('part_number') or ''
                    name = lower.get('description') or lower.get('name') or part
                    try:
                        qty = float(lower.get('quantity', '1') or 1)
                    except ValueError:
                        continue
                    found = db.rows("SELECT quantity,unit FROM inventory_items WHERE (project_id=? OR project_id IS NULL) AND ((?<>'' AND lower(part_number)=lower(?)) OR lower(name)=lower(?)) ORDER BY project_id DESC LIMIT 1", (pid, part, part, name))
                    stock = float(found[0]['quantity']) if found else 0
                    required.append({'part_number': part, 'name': name, 'required': qty, 'on_hand': stock, 'shortage': max(0, qty - stock),
                                     'unit': found[0]['unit'] if found else (lower.get('unit') or 'each'), 'source': asset['name']})
        except (OSError, csv.Error):
            continue
    return {'project_id': pid, 'parts': required, 'shortages': [x for x in required if x['shortage'] > 0]}
