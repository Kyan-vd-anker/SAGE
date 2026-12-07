# Daily Ideas Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Once a day Sage proposes one small plugin (built and enabled on your Telegram approval) and a list of up to 3 big ideas (approve/decline only), learns from the answers, and Telegram stops reporting task progress.

**Architecture:** A new `sage/ideas.py` owns an `ideas` table, the daily job, dedupe and taste. It reuses `tools._create_plugin` for building and Telegram's existing send path for delivery; callbacks join the existing offer callbacks in `telegram._handle_callback`. The scheduler gets one new default action.

**Tech Stack:** Python stdlib, SQLite (`sage/db.py`), `unittest`, plain-JS dashboard.

**Spec:** `docs/superpowers/specs/2026-12-07-daily-ideas-design.md`

## Global Constraints

- Stdlib Python only; no new dependencies.
- Constants: job at `daily@17:30`; at most 1 small plugin and 3 big ideas a day; declined topic blocked 30 days, ignored 14 days, pending/approved/built never repeat; pending older than 24 h becomes `ignored`; taste prompt uses the last 10 approved and last 10 declined titles; evidence window 14 days of chat.
- `SAGE_IDEAS=0` switches the feature off.
- Telegram callback data: `ia:<id>` approve, `id:<id>` decline.
- Generated plugins keep `permission: confirm`.
- Banned in generated plugin code (syntax-tree check): `eval`, `exec`, `compile`, `__import__`; imports of `subprocess`, `socket`, `urllib`, `http`, `requests`, `ftplib`, `smtplib`, `ctypes`; `os.system`.
- Telegram stops sending `task.done`, `task.started`, `plan.created`; keeps `project.completed`, blockers, "your turn", approvals.
- Work on `main`; commit each task and push at the end.

## Review Focus

- Model reply is prose, wrapped in a code fence, or invalid JSON: no ideas stored, no crash.
- Telegram not paired, or in quiet hours: nothing is stored or sent that day.
- Approve tapped twice (or after decline): builds once, second tap answers "already answered".
- Plugin name collides with a built-in or an existing plugin: idea becomes `failed`, nothing overwritten, you are told.
- The model proposes yesterday's idea reworded: dropped by the similarity check.
- Generated code reaching banned things via `import subprocess as s` or `from os import system`: rejected.

---

### Task 1: Telegram stops reporting task progress

**Files:**
- Modify: `sage/telegram.py` (`_notify_events`, around line 520)
- Test: `tests/test_ideas.py` (create; class `TelegramFilter`)

**Interfaces:**
- Produces: `telegram.should_send(event: dict) -> bool` — True when the event should reach Telegram (the current rule: level in success/warning/alert or kind in `{'task.started','plan.created'}`, and a known category) minus the three silenced kinds.

- [ ] **Step 1: Write the failing tests** in `class TelegramFilter(unittest.TestCase)`: `test_task_done_started_and_plan_created_are_silent` asserts `should_send({'kind': k, 'level': 'success'})` is False for `task.done`, `task.started`, `plan.created`; `test_project_finished_blockers_and_your_turn_still_sent` asserts True for `project.completed` (success), `task.blocked` (warning), `task.needs_you` (warning).
- [ ] **Step 2: Run** `python -m unittest tests.test_ideas -v`; expected FAIL (`should_send` missing).
- [ ] **Step 3: Implement `should_send(event)`** in `sage/telegram.py`, moving the `should=` logic out of `_notify_events` and calling it there; keep the `_event_category(kind) is not None` check inside it.
- [ ] **Step 4: Run** the same command; expected PASS.
- [ ] **Step 5: Commit** `git add sage/telegram.py tests/test_ideas.py && git commit -m "Telegram: stop reporting task progress, keep project finished"`

### Task 2: Reject unsafe generated plugin code

**Files:**
- Modify: `sage/tools.py` (`_create_plugin`, after the `ast.parse` at ~line 365)
- Test: `tests/test_ideas.py` (class `PluginCodeCheck`)

**Interfaces:**
- Produces: `tools.check_plugin_code(tree: ast.AST) -> None`, raises `ValueError('Generated plugin uses <name>, which plugins may not use')`; called by `_create_plugin` right after parsing.

- [ ] **Step 1: Write the failing tests**: `test_banned_constructs_rejected` loops over sources `eval('1')`, `exec('x')`, `compile('x','f','exec')`, `__import__('os')`, `import subprocess`, `import subprocess as s`, `from os import system`, `import os\nos.system('x')`, `import socket`, `import urllib.request`, `from http import client`, `import requests`, `import ctypes`, `import smtplib`, `import ftplib` and asserts each raises `ValueError`; `test_clean_plugin_passes` asserts a plugin using `json`, `pathlib`, `math` and a `run(arguments, context)` passes.
- [ ] **Step 2: Run** `python -m unittest tests.test_ideas.PluginCodeCheck -v`; expected FAIL.
- [ ] **Step 3: Implement `check_plugin_code(tree)`** with `ast.walk`: `Import`/`ImportFrom` top-level module name against the banned module set; `ImportFrom` of `os` names containing `system`; `Call` of bare `Name` in `{eval, exec, compile, __import__}`; `Attribute` call `os.system`. Call it in `_create_plugin`. Known limit (comment `shortcut:`): dynamic tricks like `getattr(__builtins__, ...)` are not caught; the per-run approval remains the backstop.
- [ ] **Step 4: Run** the class; expected PASS.
- [ ] **Step 5: Commit** `git commit -am "Plugins: reject unsafe generated code before saving"` (add the test file too).

### Task 3: The ideas table, dedupe and taste

**Files:**
- Modify: `sage/db.py` (add table in the schema block near `offers`)
- Create: `sage/ideas.py`
- Test: `tests/test_ideas.py` (class `IdeaStore`, with a `Base` setUp copied from `tests/test_presence_commands.py`)

**Interfaces:**
- Produces: table `ideas(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL, why TEXT NOT NULL DEFAULT '', topic TEXT NOT NULL DEFAULT '', plugin_name TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL, answered_at TEXT NOT NULL DEFAULT '')`.
- Produces: `ideas.add(kind, title, why, topic, plugin_name='') -> int`; `ideas.is_blocked(title: str, topic: str) -> bool`; `ideas.expire_pending() -> None`; `ideas.taste() -> dict` (`{'liked': [titles], 'disliked': [titles]}`, 10 each, newest first); `ideas.set_status(idea_id, status) -> None`.

- [ ] **Step 1: Write the failing tests**: `test_declined_and_failed_topics_blocked_30_days_ignored_14` (insert rows with `created_at`/`answered_at` 29/31 and 13/15 days old; assert `is_blocked` True/False accordingly for the same topic); `test_pending_and_approved_never_repeat`; `test_reworded_title_is_blocked` (share ≥ 60% of significant words with a recent idea → True, using the word rule from `recall._words`); `test_expire_pending_marks_older_than_24h_ignored`; `test_taste_returns_latest_ten_each`.
- [ ] **Step 2: Run** `python -m unittest tests.test_ideas.IdeaStore -v`; expected FAIL.
- [ ] **Step 3: Implement** the table and the five functions. Reuse `recall._words` for similarity. Block when the topic matches a blocked row (case-insensitive) or the title is similar to any row inside its window.
- [ ] **Step 4: Run** the class; expected PASS.
- [ ] **Step 5: Commit** `git add sage/db.py sage/ideas.py tests/test_ideas.py && git commit -m "Ideas: table, dedupe windows and taste"`

### Task 4: The daily job

**Files:**
- Modify: `sage/ideas.py`, `sage/scheduler.py` (`ACTIONS`, `DEFAULTS`)
- Test: `tests/test_ideas.py` (class `DailyJob`)

**Interfaces:**
- Consumes: Task 3 functions; `telegram.notify_ideas` (Task 5; stub with `unittest.mock.patch.object(telegram, 'notify_ideas', ...)` in these tests).
- Produces: `ideas.gather_evidence() -> dict` (`{'messages': [last 14 days of user messages, max 80, each ≤ 300 chars], 'requests': [plugin_requests with status 'proposed'], 'tools': [existing tool and plugin names]}`); `ideas.parse(reply: str) -> dict` (strips code fences, finds the first JSON object, returns `{'small': dict | None, 'big': list[dict]}`; returns the empty result on any failure); `ideas.run_daily() -> int` (count sent); `scheduler.action_ideas(payload) -> str`; default schedule `('Daily ideas', 'daily@17:30', 'ideas', {'catchup_minutes': 120})`.

- [ ] **Step 1: Write the failing tests** (patch `llm.chat` and `telegram.notify_ideas`): `test_valid_reply_stores_and_sends_one_plugin_and_big_list` (reply with 1 small, 4 big → 1 plugin row + 3 big rows, `notify_ideas` called once per message); `test_fenced_json_is_parsed`; `test_prose_reply_stores_nothing`; `test_blocked_topic_dropped`; `test_not_paired_or_quiet_stores_nothing` (`notify_ideas` returns False → rows removed or never inserted: assert table empty); `test_disabled_by_env` (`ideas.ENABLED = False` → returns 0, `llm.chat` not called); `test_small_plugin_needs_evidence` (no messages and no requests → small proposal ignored).
- [ ] **Step 2: Run** `python -m unittest tests.test_ideas.DailyJob -v`; expected FAIL.
- [ ] **Step 3: Implement** the four functions and the scheduler entries. `run_daily`: return 0 if disabled; `expire_pending()`; bail out early (no model call) when Telegram is not paired or quiet (`telegram.can_notify_ideas()`, Task 5); one `llm.chat(..., background=True)` call whose prompt contains the evidence, `taste()`, and the JSON shape `{"small": {"name","purpose","why","topic"} | null, "big": [{"title","why","topic"}]}`; drop blocked candidates; insert the rest; send; if `notify_ideas` fails delete the just-inserted pending rows.
- [ ] **Step 4: Run** the class; expected PASS.
- [ ] **Step 5: Commit** `git add sage/ideas.py sage/scheduler.py tests/test_ideas.py && git commit -m "Ideas: daily job and scheduler entry"`

### Task 5: Telegram delivery and answers

**Files:**
- Modify: `sage/telegram.py` (new `can_notify_ideas`, `notify_ideas`; `_handle_callback`), `sage/ideas.py` (`approve`, `decline`)
- Test: `tests/test_ideas.py` (class `IdeaAnswers`)

**Interfaces:**
- Produces: `telegram.can_notify_ideas() -> bool` (paired, token set, not quiet); `telegram.notify_ideas(text: str, buttons: list[tuple[int, str]]) -> bool` (one message, one Approve/Decline row per `(idea_id, label)`, callback data `ia:<id>` / `id:<id>`); `ideas.approve(idea_id: int) -> str` and `ideas.decline(idea_id: int) -> str`, each returning the reply text; both raise `ValueError('That idea was already <status>')` when not pending.
- `approve` for kind `big` sets `approved`. For kind `plugin` it sets `approved`, starts a daemon thread calling `tools._create_plugin({'name': plugin_name, 'purpose': why})`, then sets `built` (and sends "Built and enabled <name>. It will still ask before each run.") or `failed` (sends the error text).

- [ ] **Step 1: Write the failing tests** (patch `tools._create_plugin` and `telegram.notify_text`): `test_approve_big_sets_approved`; `test_decline_sets_declined_and_blocks_topic`; `test_approve_plugin_builds_once_and_reports` (call `approve` twice; second raises `ValueError`; `_create_plugin` called once; wait for the thread via `ideas.wait_for_builds()`; status `built`); `test_build_error_marks_failed_and_tells_you` (`_create_plugin` raises `ValueError('already exists')`); `test_callback_routes_ia_and_id` (call `telegram._handle_callback` with a private-chat payload for the paired chat id, patched `_answer_callback`/`_send`).
- [ ] **Step 2: Run** `python -m unittest tests.test_ideas.IdeaAnswers -v`; expected FAIL.
- [ ] **Step 3: Implement** the Telegram functions modelled on `notify_offer`/`notify_text`, the two answer functions guarded by a module lock like `offers._answer_lock`, and `ideas.wait_for_builds()` (joins outstanding build threads, for tests). Extend `_handle_callback` with `ia` and `id` actions beside `of`/`od`.
- [ ] **Step 4: Run** the class; expected PASS.
- [ ] **Step 5: Commit** `git add sage/telegram.py sage/ideas.py tests/test_ideas.py && git commit -m "Ideas: Telegram buttons, approve builds the plugin"`

### Task 6: List of approved big ideas on the Planner page

**Files:**
- Modify: `sage/routes.py` (GET `/api/ideas`), `sage/static/planner.js` (`loadPlan`, after the offers block ~line 54), `sage/static/index.html` (bump `planner.js?v=planner-6` to `planner-7`)
- Test: `tests/test_ideas.py` (class `IdeaRoute`)

**Interfaces:**
- Produces: `GET /api/ideas` → `{'ideas': [{'id','title','why','topic','answered_at'}]}` for kind `big`, status `approved`, newest first, max 50. `ideas.approved_big() -> list[dict]` backs it.

- [ ] **Step 1: Write the failing test** `test_route_lists_only_approved_big_ideas` calling `routes.get('/api/ideas', {})` with rows of mixed kind/status; assert only the approved big one returns.
- [ ] **Step 2: Run** `python -m unittest tests.test_ideas.IdeaRoute -v`; expected FAIL.
- [ ] **Step 3: Implement** `ideas.approved_big()`, the route, and in `planner.js` a `needBox` titled "Ideas you approved" listing `esc(title)` and `esc(why)` (read-only), fetched with `call('/api/ideas').then(r => r.ideas).catch(() => [])`, shown only when non-empty.
- [ ] **Step 4: Run** the class, then `node --check sage/static/planner.js` and `python -m unittest tests.test_static_syntax`; expected PASS / no output / OK.
- [ ] **Step 5: Commit** `git add sage tests && git commit -m "Planner: list approved big ideas"`

### Task 7: Docs, full run, push

**Files:**
- Modify: `CHANGELOG.md` (one bullet under Unreleased)

- [ ] **Step 1: Add the changelog bullet** describing daily ideas (what is sent, when, `SAGE_IDEAS=0`), the stricter plugin code check, and that Telegram no longer reports task progress.
- [ ] **Step 2: Run** `python -m unittest tests.test_ideas tests.test_presence_commands tests.test_static_syntax -v`; expected all PASS. Run the full suite once and compare failures to the known pre-existing ones (`test_core`, `test_engineering_api`, `test_agent_tools`); no new failures.
- [ ] **Step 3: Commit and push** `git add -A CHANGELOG.md docs && git commit -m "Daily ideas: changelog" && git push origin main`
