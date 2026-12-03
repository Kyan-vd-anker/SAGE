# Kaneo project planning — design

## Intent
All project progress (tasks, status, what is next) lives in Kaneo, self-hosted, and nowhere else. Sage reads it to answer "where is project X at?", can add and move tasks on request, and can show the board on the laptop monitor via the screen takeover. The user also uses Kaneo directly, including from the phone, for the projects in the vault folder `03 - PROJECTS/Active`.

## Goals
- One source of truth for progress: Kaneo.
- Sage answers progress questions from live Kaneo data, in chat, voice and the morning brief.
- Sage can create a task and move a task between columns when asked.
- Phone access through the Kaneo iOS app or the web page, over Tailscale.

## Non-goals
- No two-way sync of progress between Kaneo and Sage's `projects` table.
- No new board renderer in the screen takeover in the first version (progress is shown as a text item).
- No public exposure of Kaneo (no Funnel, no router port).
- Sage does not edit or delete Kaneo projects or workspaces, only tasks.

## Anti-goals
A second place that holds progress. Sage silently failing to answer when Kaneo is down.

## Approaches (user chose option 1)
1. **Kaneo owns progress, Sage keeps the project list (chosen).** `projects` rows stay as identity plus a `kaneo_project_id` link; status, tasks and next action are read from Kaneo.
2. Two-way sync of both. Rejected: breaks "no other place", conflict risk.
3. Remove Sage's `projects` table. Rejected: touches planner, autonomy, agent context and vault sync at once; hard to undo.

## Design
- **Module** `sage/addons/kaneo/` (`module.json`, `module.py`), same contract as `octoprint` and `screen`. Config in `sage/config.py`: `KANEO_URL`, `KANEO_API_KEY`, `KANEO_WORKSPACE_ID` (env `SAGE_KANEO_*`). Calls use `Authorization: Bearer <key>` against `<KANEO_URL>/api` with the standard library.
- **Tools:** `project_progress(project?)` (all projects, or one: counts per column, overdue, the next tasks), `add_task(project, title, description?, priority?, due?)`, `move_task(task, column)`, and `show_progress_on_screen(project?)` which formats the same data as a `text` item for the screen module.
- **Every project gets a board (user requirement):** any active Sage project without a Kaneo board gets one automatically. A reconcile pass in the scheduler loop covers all project creation paths and retries if Kaneo was down; the two user-facing creation points also create it immediately. An existing Kaneo project with the same name is linked, not duplicated.
- **Link:** new nullable column `projects.kaneo_project_id` (migration in `sage/db.py`). Created or matched by name.
- **Readers rewired:** every place that reads a project's status or next action (`planner`, `userprofile`, `agent` context, `autonomy`, `vault_projects`, `jobs`, server project endpoints) calls one helper `kaneo.progress(project_id)`. It caches for 60 s and falls back to the last known value, marked stale, when Kaneo is unreachable. When `KANEO_URL` is unset the old fields are used, so nothing breaks before setup.
- **Vault notes:** `vault_projects.sync_project` stops writing progress and writes a link to the Kaneo project instead. Design notes and research stay as documents.
- **Import (my call):** a one-time command creates Kaneo projects for existing Sage projects and for each project note/folder found in `03 - PROJECTS/Active`, matching by name so nothing is duplicated, then links them. Existing tasks in notes are not parsed in the first version.
- **Phone:** Kaneo runs in Docker on the Kali PC. Expose it with its own `tailscale serve` HTTPS port (for example 8444). `CLIENT_URL` must equal that tailnet URL. The iOS app has a self-hosted option; Android is not available yet, so the web page is the fallback.

## Constraints
- Kaneo needs about 2 GB RAM and Postgres; the Kali PC must have room. Image architecture (arm64 vs x86) was not verified.
- The API key is a secret: stored in the systemd override, never logged, never sent to the model.
- All task text from Kaneo is treated as untrusted data in Sage's prompts.

## Left to the builder
- The exact auth secret env var and default column slugs (verify at install against the running instance's `/api/openapi`).
- The endpoint that lists columns and the update paths for priority and due date.
- Webhooks are unused in version one (polling plus cache is enough).
- A short `kaneo/README.md` with the Docker compose file and the setup steps.
