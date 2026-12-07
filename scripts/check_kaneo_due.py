"""Check Sage's Kaneo due-date route against your board without changing anything real.
Run on the box that has the SAGE_KANEO_* variables:  python scripts/check_kaneo_due.py <kaneo-project-id>
It finds an open task that already has a due date, writes the same date back through kaneo.set_due, and reads it again."""
import sys
from sage import kaneo

tasks = [t for t in kaneo.list_tasks(sys.argv[1]) if not t.get('_final') and (t.get('dueDate') or t.get('due_date'))]
if not tasks:
    sys.exit('No open task with a due date on that board: give one a date in Kaneo first.')
t = tasks[0]
old = str(t.get('dueDate') or t.get('due_date'))[:10]
print('task', t['id'], t.get('title'), 'due', old)
print('response:', kaneo.set_due(t['id'], old))
back = next(x for x in kaneo.list_tasks(sys.argv[1]) if x['id'] == t['id'])
print('after:', back.get('dueDate') or back.get('due_date'))
