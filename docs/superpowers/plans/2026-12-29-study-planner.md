# Study Planner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A small self-hosted app that turns subjects, exam dates, sheets, sport and a lecture calendar into "the one thing to do now", and makes that pleasant.

**Architecture:** `plan.py` is a pure function from settings, history, lectures and the time to a list of blocks; nothing planned is stored. `ics.py` reads the calendar link. `planner.py` keeps JSON state, serves one page and runs the Telegram bot.

**Tech Stack:** Python 3.13 standard library, one HTML file with plain JavaScript, `unittest`, Docker Compose with `python:3.13-slim`.

**Spec:** `docs/superpowers/specs/2026-12-29-study-planner-design.md`

## Global Constraints

- Python standard library only. No pip packages, no Dockerfile, no JavaScript libraries or outside assets.
- Everything lives in `homelab/planner/`; tests in `tests/test_planner.py`. Nothing imports from or calls Sage.
- Published on `127.0.0.1:5091` only; `tailscale serve --https=8453`. `TZ=Europe/Amsterdam`.
- Every POST needs the header `X-Planner: 1` (same reason as `X-Printq`).
- JSON files are written to a temporary file, then `os.replace`d.
- The Telegram token and the ICS link are secrets: never printed, never in an exception message that gets printed.
- All times inside the app are naive local `datetime`s. The Windows dev machine has no `tzdata`, so tests use floating ICS times, never `TZID`.
- No red, no "overdue", no "missed", no streaks in any user-facing text.
- Run tests with `python -m unittest discover -s tests -p test_planner.py -v`.
- Work on `main`; commit only the files of the task (the tree holds unrelated changes).

## Review Focus

- A single lecture moved or cancelled in a repeating series (`RECURRENCE-ID`): shown once, at the new time. Test in Task 1.
- First run with nothing filled in (no subjects, no ICS link): an empty plan and a friendly "add a subject", no crash. Test in Task 2.
- Exam date today or past, or `sheets_done` greater than `sheets`: the subject gets no blocks, no division by zero. Test in Task 2.
- A button on an old Telegram message, or a double tap: recorded once, never on the wrong block. Test in Task 4.
- Bad setup input (end before start, difficulty 9, unreadable date): refused with a message, the saved file untouched. Test in Task 4.

## Shared data shapes

```
config = {"week_hours": 20,
          "windows": {"0": [["09:00","18:00"]], ... "6": []},       # 0 = Monday
          "busy": [{"day": 0, "start": "12:00", "end": "13:00", "name": "Work"}],
          "ics_url": "",
          "subjects": [{"id": "ab12", "name": "Statistics", "match": "statistics", "difficulty": 4,
                        "exam": "2027-01-20", "start": "2026-11-02", "sheets": 10, "exams": 3,
                        "sheets_done": 0, "exams_done": 0}],
          "activities": [{"id": "cd34", "name": "Running", "per_week": 2, "minutes": 60,
                          "days": [1, 3], "at": None}]}             # at: None or "17:00"
record = {"key": str, "at": "2027-01-04T15:30", "result": "got|struggled|couldnt|unfinished|skip|done",
          "minutes": int, "score": int | None}
lecture = {"start": datetime, "end": datetime, "title": str}
block  = {"key": str, "kind": "sheet|redo|exam|activity", "ref": str,   # subject or activity id
          "title": str, "start": datetime, "end": datetime}
keys: "<subject>:sheet:<n>"  "<subject>:exam:<n>"  "<activity>:act:<isoyear>-<isoweek>:<i>"
      (a redo keeps its sheet's key; kind says it is a redo)
```

---

### Task 1: Lectures from the ICS link

**Files:** Create `homelab/planner/ics.py`, `tests/test_planner.py`

**Interfaces — Produces:**
- `ics.parse(text: str, start: datetime, end: datetime) -> list[lecture]`, sorted by start
- `ics.fetch(url: str) -> str`, raising `ValueError` or `ConnectionError` with no URL in the message

- [ ] **Step 1: Write the failing tests.** Import the module the way `tests/test_printq.py` does (`sys.path.insert` of `homelab/planner`). Use floating times.
  - `test_weekly_lecture_with_exception_date`: `DTSTART:20270104T090000`, `DTEND:20270104T110000`, `RRULE:FREQ=WEEKLY;COUNT=3`, `EXDATE:20270111T090000` gives starts 4 Jan and 18 Jan 09:00.
  - `test_moved_instance_replaces_original`: same series plus a second VEVENT with the same `UID`, `RECURRENCE-ID:20270111T090000`, `DTSTART:20270112T130000` gives 4 Jan 09:00, 12 Jan 13:00, 18 Jan 09:00.
  - `test_ignored_entries`: all-day, `STATUS:CANCELLED` and `TRANSP:TRANSPARENT` events give `[]`.
  - `test_folded_and_escaped_title`: a `SUMMARY` split over two lines containing `\,` comes back whole with a plain comma.
  - `test_fetch_refuses_unsafe_links`: `ics.fetch` raises `ValueError` for `http://example.com/a.ics`, `https://127.0.0.1/a.ics` and `https://user:pw@example.com/a.ics`.
- [ ] **Step 2: Run tests.** Expected: import error.
- [ ] **Step 3: Implement.** Copy from `sage/outlook.py`, keeping behaviour: `_validate_ics_url`, `_public_ics_addresses`, `_PublicHTTPSConnection`, `_PublicHTTPSHandler`, `_ICSRedirectHandler`, `_unescape_ics`, `_parse_ics_datetime`, `_matches_weekday_rule`, `_recurrence_occurrences`, `_parse_ics_events`, and the 2 MB limit. Changes: drop the `dateutil` fallback (unknown zone raises `ValueError`); convert results to naive local; `webcal://` becomes `https://`; a VEVENT with `RECURRENCE-ID` also excludes that time from its series.
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Commit** `planner: read lectures from an ICS link`.

### Task 2: Planning sheets into free time

**Files:** Create `homelab/planner/plan.py`; modify `tests/test_planner.py`

**Interfaces — Produces:**
- `plan.build(config: dict, history: list[record], lectures: list[lecture], now: datetime, current: block | None = None) -> {"blocks": list[block], "short": dict[str, float], "progress": dict[str, dict]}`
  - `blocks`: from `now` to Sunday night, in time order; `current`, if given, is first and unchanged
  - `short`: subject id to hours that do not fit before its exam (only when > 0)
  - `progress`: subject id to `{"done": int, "total": int, "got": int, "days": int}`

**Rules**
- Free = windows − busy slots − lectures. Block starts fall on a 15-minute mark: the earliest is `floor15(now)`, or `ceil15(last record's at + 15 min)` if later. 15 minutes between blocks.
- Weekly study budget = `min(0.8 * week_hours, free hours)`, minus this Monday-to-Sunday's recorded study minutes (every result but `skip`).
- Sheet 90 min; a shorter gap takes a part (≥ 30 min). After `unfinished`, the remaining minutes are `90 - spent`, at least 30.
- Sheet N (N > `sheets_done`) opens in course week N (week 1 holds `start`): Monday 00:00, or the end of that week's first lecture whose title contains `match` (case-insensitive; `match` defaults to the name).
- Next block: the subject with the highest `difficulty * open_minutes / max(days_to_exam, 1)` that has an opened task; never three blocks of one subject in a row while another has a task.
- Exam date ≤ today: no blocks. A key answered `skip` today is not placed again today.
- One task appears once, except that a part's remainder may follow later.

- [ ] **Step 1: Write the failing tests** with a `config(**changes)` helper (one subject, windows 09:00–18:00 Monday to Friday) and `NOW = datetime(2027, 1, 4, 9, 0)` (a Monday):
  - `test_first_block`: title `"Statistics: sheet 1, without notes"`, 09:00–10:30.
  - `test_lecture_is_busy_and_opens_the_sheet`: a matching lecture 09:00–11:00 gives a first block at 11:00.
  - `test_only_80_percent`: `week_hours=10`, 20 sheets all open: study minutes this week == 480.
  - `test_recorded_time_counts`: 420 recorded minutes this week leave 60.
  - `test_urgent_subject_first_and_no_three_in_a_row`
  - `test_skip_is_not_replaced_today`
  - `test_same_inputs_same_plan`
  - `test_empty_config`: no subjects, no windows: `blocks == []`, `short == {}`.
  - `test_past_exam_and_overdone_counts`: exam today, and `sheets_done=12` with `sheets=10`: no blocks, no error.
- [ ] **Step 2: Run tests.** Expected: FAIL.
- [ ] **Step 3: Implement** `plan.build`: one helper for the free gaps of a day, then one loop over gaps that fills the next block.
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Commit** `planner: fill free time with exercise sheets`.

### Task 3: Redos, past exams, sport and "does it fit"

**Files:** modify `homelab/planner/plan.py`, `tests/test_planner.py`

**Interfaces — Consumes/Produces:** `plan.build`, same signature.

**Rules**
- Redo: 45 min, due after the sheet's latest result: `couldnt` 3 days, `struggled` 7, `got` 21; clamped to the day before the exam.
- Past exams `exams_done+1 .. exams`: only in the 21 days before the exam, 180 min (a gap ≥ 90 takes a part), at most one per subject per day. Title `"Statistics: past exam 2, timed"`.
- Within a subject: past exam (in its window), then due redo, then lowest open sheet.
- A past exam with `score < 60`: finished sheets whose latest result is not `got` become due now; if all are `got`, the three oldest.
- Activities are placed before study, `per_week` minus those answered `done` this week, at most one of the same activity a day. Preferred `days` first, then others. With `at`: only on preferred days at that time, not over a lecture. Without: first free gap long enough. A `skip` moves it to a later day, or drops it.
- `short`: subjects in exam order; needed = open sheet, redo and exam minutes, cumulative; capacity = weeks until that exam × weekly budget. Report the positive difference in hours, one decimal.

- [ ] **Step 1: Write the failing tests:** `test_redo_dates` (3, 7, 21 days), `test_redo_never_after_exam`, `test_past_exam_only_in_last_three_weeks`, `test_low_score_brings_redos`, `test_activity_on_preferred_day`, `test_fixed_time_activity`, `test_skipped_activity_moves_then_drops`, `test_short_reports_hours` (2 h a week, 10 sheets, exam in 14 days: capacity 3.2 h, needed 15 h, `short == {id: 11.8}`).
- [ ] **Step 2: Run tests.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Commit** `planner: redos, past exams, activities and shortfall`.

### Task 4: State, answers and the web API

**Files:** Create `homelab/planner/planner.py`; modify `tests/test_planner.py`

**Interfaces — Produces:**
- `class App(data_dir: str, clock=datetime.now, fetch=ics.fetch)`
  - `save_config(new: dict) -> dict` (validates; raises `ValueError`)
  - `view() -> {"now": block|None, "today": [...], "week": [...], "done_today": bool, "short", "progress", "days_shown_up": int, "calendar_read": str|None}` (datetimes as `"YYYY-MM-DDTHH:MM"`)
  - `answer(key: str, result: str, score: int | None = None) -> bool` (False if `key` is not the current block)
  - `shorten(key: str) -> bool`: the current block ends 25 minutes from now
  - `tick() -> block | None`: returns a block once, the moment it becomes current
- HTTP: `GET /`, `GET /api/view`, `GET /api/config`, `POST /api/config|answer|shorten`
- Files in `data_dir`: `config.json`, `state.json` (`history`, `current`, `short_key`), `calendar.ics` (last good copy, re-read hourly)

**Rules**
- Current = the first planned block with `start <= now`. It stays until answered, the next block's start, or midnight; when it lapses, record nothing except `skip` for an activity.
- A shortened block records its real length, so a sheet answered `unfinished` returns with the rest.
- `done_today`: something was answered today and no block is left today. `days_shown_up`: distinct dates with a result other than `skip`.
- `answer` accepts `done|skip` for activities and `got|struggled|couldnt|unfinished|skip` for study; a past exam also needs `score` 0–100 unless `skip` or `unfinished`.

- [ ] **Step 1: Write the failing tests** (temporary directory, fake clock and fetch): `test_tick_announces_once`, `test_answer_records_and_moves_on`, `test_stale_or_double_answer_ignored`, `test_unanswered_block_gives_way_to_next`, `test_shorten`, `test_bad_config_keeps_old_file` (end before start, difficulty 9, exam `"soon"`), `test_broken_calendar_uses_last_copy`, `test_days_shown_up_and_done_today`, `test_post_needs_header` (403 on a server on port 0).
- [ ] **Step 2: Run tests.** Expected: FAIL.
- [ ] **Step 3: Implement**, following `serve()` in `homelab/3dprint/printq/printq.py`: `ThreadingHTTPServer` on `0.0.0.0:8000`, one lock around `App`. Limit POST bodies to 64 kB.
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Commit** `planner: state and web API`.

### Task 5: Telegram

**Files:** modify `homelab/planner/planner.py`, `tests/test_planner.py`

**Interfaces:**
- Consumes: `App.tick`, `App.answer`, `App.shorten`
- Produces: `class Bot(token, chat_id, app, call=None)` with `announce(block)`, `handle(update: dict)`, `recap(now) -> str | None`; `call(method, data) -> result` wraps the Bot API and is replaced in tests

**Rules**
- Message: `"<title>\n14:00–15:30"`, buttons `Got it / Struggled / Couldn't / Not finished / Skip / Just 25 min`; activities `Done / Skip`; past exams `<40 / 40–59 / 60–79 / 80+` (scores 30, 50, 70, 90, result `got` from 60, else `struggled`) plus `Not finished / Skip`.
- `callback_data` = `"<result>|<key>"`, at most 64 bytes. Updates from any other chat are ignored. A stale button answers `"Already sorted."`.
- After an answer, reply with one short encouraging line; after the last block of the day: `"That's today done. The evening is yours."`
- Recap: Sunday 18:00, once per week (remembered in `state.json`): sheets, past exams, activities and hours done. Nothing done means no message.

- [ ] **Step 1: Write the failing tests:** `test_announce_buttons`, `test_button_records`, `test_other_chat_ignored`, `test_stale_button`, `test_recap_once_and_never_empty`.
- [ ] **Step 2: Run tests.** Expected: FAIL.
- [ ] **Step 3: Implement.** `getUpdates` long poll in one thread, offset kept in `state.json`; a second thread calls `tick()` and `recap` every 30 s. Print only exception class names, as `printq.Telegram` does. No token: no threads for Telegram, page works.
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Commit** `planner: Telegram messages and buttons`.

### Task 6: The page

**Files:** Create `homelab/planner/index.html`; modify `homelab/planner/planner.py` (already serves it)

**Interfaces — Consumes:** the Task 4 HTTP API.

- [ ] **Step 1: Build the page with the `frontend-design` skill.** Phone first, one file, system fonts, light and dark from `prefers-color-scheme`. Views: **Now** (big card with title, time, answer buttons, "Tired? Just 25 minutes"; "later today" underneath), **Week**, **Subjects** (progress bar of done/total, got count, days to exam, and "about N hours more than fits" when short), **Setup** (everything in `config`, saved with one button, server errors shown beside it).
  - Done-for-today screen: "You're done. The evening is yours."
  - "You've shown up N days." A short animation on an answer, off under `prefers-reduced-motion`.
  - No subjects yet: one line and a button to Setup.
  - Buttons are real `<button>`s with visible focus, targets ≥ 44 px, all text from data set with `textContent`. Refresh the view every 60 s, but never while Setup is open.
- [ ] **Step 2: Try it.** Run `python homelab/planner/planner.py` with `DATA_DIR` in a temporary folder and `PORT=5091`; in the Browser pane add a subject and an activity, answer a block. Check at 375 px wide, light and dark, and the console for errors. Screenshot Now and Subjects for the user.
- [ ] **Step 3: Commit** `planner: web page`.

### Task 7: Running it on the PC

**Files:** Create `homelab/planner/compose.yml`, `connect-telegram.sh`, `README.md`, `.gitignore` (`data/`, `*.env`); modify `homelab/home/services.json`, `homelab/home/README.md` only if the list of steps changes

- [ ] **Step 1: compose.yml** shaped like `homelab/home/compose.yml`: `name: planner`, `python:3.13-slim`, `restart: unless-stopped`, `user: "1000:1000"`, `ports: ["127.0.0.1:5091:8000"]`, `.:/app:ro`, `./data:/data`, `env_file: [{path: ./data/telegram.env, required: false}]`, `TZ=Europe/Amsterdam`, `DATA_DIR=/data`, `mem_limit: 128m`.
- [ ] **Step 2: connect-telegram.sh** from `homelab/3dprint/connect-telegram.sh`, writing `data/telegram.env`. README says to make a new bot (two programs cannot read one bot's replies).
- [ ] **Step 3: README**: `mkdir -p data`, `docker compose up -d`, `sudo tailscale serve --bg --https=8453 http://127.0.0.1:5091`, where the ICS link goes, no login so never expose it further, data is covered by `homelab/backup`.
- [ ] **Step 4: Add to services.json:** `{"tag": "plan", "name": "Study planner", "what": "What to do now", "check": "127.0.0.1:5091", "local": "http://127.0.0.1:5091/", "tailnet": "https://{host}:8453/"}`
- [ ] **Step 5: Verify.** Whole test file passes; `python -c "import json; json.load(open('homelab/home/services.json'))"` succeeds; `docker compose -f homelab/planner/compose.yml config` if Docker is available, otherwise say it was not checked.
- [ ] **Step 6: Commit** `planner: run it in the homelab`. `services.json` already had uncommitted changes: stage only the new line, or leave that file uncommitted and say so.
