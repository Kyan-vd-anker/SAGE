# Autonomous projects with deadlines — design (approved)

**Why:** the user wants projects Sage finishes alone, never using them, with deadlines.

**Goals:** per-project `autonomous` flag; deadline from Kaneo task due dates (fallback `projects.due_date`); Sage may move Kaneo dates; at-risk/overdue surfaced.
**Non-goals:** Telegram pings, new Kaneo project-level deadline, two-way task sync.
**Anti-goal:** an autonomous project that still shows in Needs-you or creates a user task.

## Approaches
Chosen: flag + guards at the existing choke points + Kaneo-derived deadline. Rejected: user-less assignee globally (too broad); Sage-only deadlines (ignores Kaneo planning).

## Behaviour
- `projects.autonomous` INTEGER default 0; toggled in dashboard and chat.
- Autonomous: assignee forced `sage`; physical/user tasks skipped and logged; blocked/needs-input becomes a logged assumption and the task continues; no `task.needs_you` events; excluded from Needs-you view.
- Deadline = latest open Kaneo task `dueDate`, else `projects.due_date`. `kaneo.set_due` lets Sage move dates (logged). Endpoint to verify.
- Daily scheduler check: status on-track / at-risk (remaining estimate_minutes exceeds time left) / overdue; at-risk raised in queue order; badges in UI and morning brief; no Telegram.
- Builder's calls: capacity = 4 working hours/day; log = project description-independent `events`/task note.
