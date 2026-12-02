# Proactive Offers Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sage occasionally offers help based on what Kyan is working on (Telegram and dashboard, Accept/Decline), and only acts after an Accept.

**Architecture:** New `sage/offers.py` holds the `offers` table, three built-in rules, the limiter, wording and accept/decline. Rules (built-in and from modules via `api.offer_rule`) return candidates; one `offers.tick()` called from the scheduler loop gates them through the limiter and delivers. Accept creates a Sage-assigned planner task, so the existing planner and approval rules still apply.

**Tech Stack:** Python stdlib, SQLite (`sage/db.py`), existing `events`, `telegram`, `planner`, `llm` modules, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-02-proactive-offers-design.md`

## Global Constraints

- Stdlib only, no new dependencies.
- Defaults: max 2 offers a day, quiet hours 22:00 to 08:00 local, `SAGE_OFFERS=0` turns the feature off.
- Speech is off for offers unless the candidate sets `important=True`.
- Nothing runs before an Accept. A failure anywhere must never break the scheduler loop (log with `db.log_action`, continue).
- Tests use a temp DB and no network (copy the `setUp` pattern in `tests/test_brief.py`).

## Review Focus

- Clock changes across midnight: the daily cap counts offers since local midnight, not the last 24 hours.
- Telegram not paired or token missing: the offer still lands on the dashboard and counts toward the cap.
- Fast model offline or returns junk or empty text: falls back to the rule's own text.
- Accepting or declining the same offer twice, or an id that does not exist: no second task, clear error.
- A broken module rule raises: other rules still run.

---

### Task 1: Limiter and storage

**Files:**
- Modify: `sage/db.py` (add table next to `chronicle_seen`, line ~123), `sage/config.py` (flags next to `CHRONICLE_ENABLED`, line ~119)
- Create: `sage/offers.py`
- Test: `tests/test_offers.py`

**Interfaces:**
- Produces:
  - config: `OFFERS_ENABLED` (`_flag("SAGE_OFFERS", True)`), `OFFERS_PER_DAY` (int, env `SAGE_OFFERS_PER_DAY`, 2), `OFFERS_QUIET` (str `"22-8"`, env `SAGE_OFFERS_QUIET`, "start-end" hours, local).
  - table `offers(id INTEGER PRIMARY KEY, kind TEXT, key TEXT, text TEXT, action TEXT, status TEXT DEFAULT 'pending', important INTEGER DEFAULT 0, created_at TEXT, answered_at TEXT)`; status is `pending|accepted|declined`.
  - `offers.allowed(kind: str, key: str, now: datetime) -> bool` (limiter).
  - `offers.in_quiet_hours(now: datetime) -> bool`.

- [ ] **Step 1: Write failing tests in `tests/test_offers.py`** (class `OffersBase` with the temp-DB `setUp` from `tests/test_brief.py`). Tests: `test_daily_cap` (2 offers inserted today, third candidate `allowed` is False; yesterday's offers do not count, including one at 23:59 the previous local day), `test_quiet_hours` (23:00 and 07:59 True, 08:00 and 21:59 False, and a quiet range that does not wrap such as `"1-5"`), `test_same_key_never_repeats` (any status), `test_decline_snoozes_kind_for_3_days`, `test_three_declines_in_a_row_mutes_kind` (last 3 offers of that kind all declined → not allowed even after 3 days), `test_accept_resets_the_mute`.
- [ ] **Step 2: Run** `python -m unittest tests.test_offers -v` (or `-s tests -p test_offers.py` if `tests` is not a package; earlier runs needed `-s tests`). Expected: FAIL (module missing).
- [ ] **Step 3: Add the table and the three config values.** Follow the existing `CREATE TABLE IF NOT EXISTS` style in `db.py`. Add the flags in `config.py`.
- [ ] **Step 4: Implement `allowed` and `in_quiet_hours` in `sage/offers.py`.** Use `db.rows` and `reminders.local_now()` for local time; compare ISO strings in UTC for stored timestamps (same as `scheduler._run_due`).
- [ ] **Step 5: Run the tests.** Expected: PASS.
- [ ] **Step 6: Commit** `git add sage/db.py sage/config.py sage/offers.py tests/test_offers.py && git commit -m "Offers: storage and limiter"`

### Task 2: Rules, module hook and wording

**Files:**
- Modify: `sage/modules.py` (add `API.offer_rule`, `Module.offer_rules`, `offer_candidates(now)` beside `brief_lines`), `sage/offers.py`
- Test: `tests/test_offers.py`, `tests/test_modules.py` (one test)

**Interfaces:**
- Consumes: `chronicle` memories (`memories.source` = `'event: <kind>'`, newest first; confirm the exact kind names for workshop notes, test results and printer outcomes in `chronicle.drain()` before writing the rules), `openscad.list_designs()`.
- Produces:
  - A candidate is a dict `{'kind': str, 'key': str, 'text': str, 'action': str, 'important': bool}`; `action` is the prompt given to Sage on Accept.
  - `API.offer_rule(fn)`: `fn(now) -> list[candidate]`, same registration style as `brief_section`.
  - `modules.offer_candidates(now) -> list[candidate]`: skips a rule that raises, like `brief_lines`.
  - `offers.RULES`: list of the three built-in rule functions `(now) -> list[candidate]`:
    - `commits_without_tests`: 4 or more `commit` events in the last 24 h and no `test` event in that window. Key `commits:<local date>`. Text "You've made N commits today with no test run. Want me to write tests?".
    - `repeated_print_failures`: 2 or more printer events containing "failed" in 7 days. Key `printfail:<local date>`. Offers to look at the failures and suggest settings.
    - `part_without_model`: a workshop note in the last 48 h that mentions a part word (`bracket|mount|housing|enclosure|case|holder|adapter`) and no OpenSCAD design updated since that note. Key `model:<note memory id>`. Offers to model it in OpenSCAD.
  - `offers.word(candidate) -> str`: one friendly sentence from the fast model (`llm.chat(..., background=True)`, short `max_tokens`, short timeout); returns `candidate['text']` when the model raises, answers empty, or answers longer than 240 characters.

- [ ] **Step 1: Write failing tests.** Per rule: one positive fixture and one negative (3 commits; a test event present; 1 failure; a design newer than the note). `test_word_falls_back` with `llm.chat` patched to raise and to return `''`. In `tests/test_modules.py`: a module whose `offer_rule` raises does not stop another module's rule; `modules.offer_candidates` returns the good one.
- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement** `API.offer_rule` and `offer_candidates` following `brief_section` / `brief_lines` exactly (include the rule count in `Module.summary()` is not needed). Implement the three rules and `word`.
- [ ] **Step 4: Run to verify PASS.**
- [ ] **Step 5: Commit** `git commit -m "Offers: rules, module hook, wording"`

### Task 3: Tick, delivery, accept and decline

**Files:**
- Modify: `sage/offers.py`, `sage/scheduler.py` (`_loop`, add a 300-second block like `last_plan`), `sage/telegram.py` (callbacks and `notify_offer`), `sage/routes.py`
- Test: `tests/test_offers.py`

**Interfaces:**
- Consumes: `planner.create_task(title, description, assignee='sage', project_id=None, kind=None, acceptance='')`, `events.publish(kind, title, body, level, data)`, `telegram._send(chat_id, text, markup)`, `telegram._setting('telegram_chat_id')`, `modules.offer_candidates`.
- Produces:
  - `offers.tick(now=None) -> int`: returns the number delivered; at most one per call. Does nothing when `OFFERS_ENABLED` is false or in quiet hours. Collects `RULES` plus module candidates, takes the first candidate for which `allowed` is True, words it, inserts the row, calls `deliver(offer_id)`.
  - `offers.deliver(offer_id)`: publishes event `offer.ready` (title = offer text, level `info`, data `{offer_id, important}`) and calls `telegram.notify_offer(offer_id, text)`; Telegram errors are swallowed.
  - `offers.accept(offer_id) -> dict` creates a Sage task (title = first 120 chars of the offer text, description = `action`), sets status `accepted`, publishes `offer.answered`. `offers.decline(offer_id) -> dict` sets `declined`. Both raise `ValueError` for an unknown id or an offer that is not `pending`.
  - `offers.pending() -> list[dict]`.
  - `telegram.notify_offer(offer_id, text) -> bool`: sends text with buttons `Accept` (`of:<id>`) and `Decline` (`od:<id>`); `_handle_callback` handles `of` and `od` by calling `offers.accept` / `offers.decline` and replying with one line.
  - Routes: `GET /api/offers` → pending list; `POST /api/offers/<id>/accept` and `/decline` (follow how `routes.py` dispatches other id-based POSTs).

- [ ] **Step 1: Write failing tests.** `test_tick_delivers_one_and_respects_cap` (rules patched to return 3 candidates; first tick delivers 1, repeated ticks stop at 2), `test_tick_quiet_and_disabled`, `test_dashboard_gets_offer_without_telegram` (no chat id: row and event still exist, counts toward the cap), `test_accept_creates_sage_task_once` (second accept raises, one task exists, `assignee == 'sage'`), `test_decline_then_same_key_not_offered`, `test_unknown_id_raises`. Patch `telegram.notify_offer` and `planner.create_task` where the test is not about them.
- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement** the functions above. In `scheduler._loop`, wrap `offers.tick()` in `try/except` with `_log('offers', exc)`.
- [ ] **Step 4: Run to verify PASS.** Also run the full suite and compare with the baseline (43 known failures, 523 tests before this work): `python -m unittest discover -s tests`.
- [ ] **Step 5: Commit** `git commit -m "Offers: delivery, accept and decline"`

### Task 4: Dashboard and speaker

**Files:**
- Modify: `sage/static/planner.js` (an "Offers" list with Accept/Decline buttons near the Planner "needs you" area; bump the cache-buster in `sage/static/index.html`), `sage/voice.py` (near line 436, speak `offer.ready` only when `data.important`)
- Test: `tests/test_static_syntax.py` already covers JS syntax; add one voice test only if the existing voice tests make it simple.

**Interfaces:**
- Consumes: `GET /api/offers`, `POST /api/offers/<id>/accept|decline`, event kind `offer.ready` from the existing event stream (`planner.js:216` handles event kinds).

- [ ] **Step 1: Add the dashboard list.** It refreshes on an `offer.ready` or `offer.answered` event and shows nothing when there are no offers. Follow the existing button and list styles in `style.css`; no new CSS framework.
- [ ] **Step 2: Add the speaker rule in `voice.py`.**
- [ ] **Step 3: Verify.** Run `python -m unittest tests.test_static_syntax -v` (PASS). Start the dashboard preview, insert one pending offer row into a temp DB, confirm it renders and Accept removes it.
- [ ] **Step 4: Commit** `git commit -m "Offers: dashboard list and speaker"`

### Task 5: Docs

**Files:**
- Modify: `README.md` (short "Offers" section near "Daily brief": what it is, `SAGE_OFFERS`, `SAGE_OFFERS_PER_DAY`, `SAGE_OFFERS_QUIET`, and `api.offer_rule` in the Modules section), `CHANGELOG.md` (Unreleased entry; the file may use CRLF, keep the existing line endings)

- [ ] **Step 1: Write both.** Mention that Sage only offers and never acts before an Accept.
- [ ] **Step 2: Commit** `git commit -m "Offers: docs"`
