# Recordings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A phone recording sent from an iPhone Share-sheet Shortcut is transcribed, summarized in several passes, and shown on a new Recordings page.

**Architecture:** A new `sage/recordings.py` owns storage, the streamed upload, the transcribe-then-summarize pipeline and its prompts. Uploads arrive on the voice gateway (phone token) or the main server (login), are streamed to `data/recordings/`, and queue a job of kind `recording` on the existing job worker. A plain `recordings.js` page polls the main server for status and results.

**Tech Stack:** Python stdlib server, SQLite, `faster-whisper` (already used by `voice.py`), local LLM via `llm.chat`, plain HTML/CSS/JS. Tests are `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-08-recordings-design.md`

## Global Constraints

- Work and push on `main`; commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- No new Python or JS dependencies. Audio never leaves the machine.
- Caps: `MAX_BYTES = 2 * 1024**3` (2 GB), `MAX_SECONDS = 6 * 3600`, chunk size `CHUNK_WORDS = 2500`.
- Allowed upload extensions: `.m4a .mp3 .wav .aac .ogg .opus .flac .webm .mp4`.
- Statuses are exactly `uploading | uploaded | transcribing | summarizing | done | failed`.
- The voice gateway upload needs `SAGE_PHONE_TOKEN` (Bearer); the main-server upload needs the login cookie and passes the `Origin` check already in `Handler.request_trusted`.
- Every timestamp shown to the user is `h:mm:ss` or `m:ss`, derived from segment start seconds.
- The test files patch `config.DATA`, `DB_PATH`, `VAULT`, `WORKSPACE` to a temp dir (see `tests/test_ideas.py` `Base`).

## Review Focus

- An upload that stops early, or whose Content-Length is wrong: no row, no `.part` file left, error returned.
- A file named `../x.mp3`, or text renamed to `.mp3`: stored under the id only, and refused by the header check.
- A silent or empty recording: ends `failed` with "No speech found", never an empty summary marked `done`.
- The model answers with prose or broken JSON: one retry, then the raw text becomes the summary and `result_json.partial = true`; never an exception that leaves the row stuck in `summarizing`.
- A restart or `BackgroundInterrupted` mid-job: the saved transcript is reused, the job requeues, nothing is lost.
- No phone token, a wrong token, or the main-server upload without login: refused before any bytes are written.

---

### Task 1: Storage and streamed upload

**Files:**
- Create: `sage/recordings.py`
- Modify: `sage/db.py` (add the `recordings` table next to `ideas`)
- Test: `tests/test_recordings.py`

**Interfaces:**
- Produces (used by later tasks):
  - `ALLOWED`, `MAX_BYTES`, `MAX_SECONDS`, `CHUNK_WORDS` as in Global Constraints.
  - `audio_dir() -> Path` (`config.DATA / 'recordings'`, created on use).
  - `save_upload(reader, length: int, name: str, title: str = '', kind: str = 'auto') -> int`. `reader` has `.read(n)`. Returns the recording id. Raises `ValueError` (message safe to show) for a bad name/type/size, and `OSError` is not swallowed.
  - `get(recording_id) -> dict | None`; `listing() -> list[dict]` (newest first, without `transcript_json`/`result_json` bodies, with `has_result: bool`); `audio_path(recording_id) -> Path | None`; `delete(recording_id) -> bool`; `set_status(recording_id, status, progress=None, error='')`.
- Consumes: `jobs.create(title, prompt, kind, context)`.

- [ ] **Step 1: Write the failing tests** in `tests/test_recordings.py` (`Base` setUp like `tests/test_ideas.py`, plus a `FakeReader(bytes)` with `.read(n)`):
  - `test_upload_streams_to_disk_and_queues_a_job`: `save_upload(FakeReader(b'ID3' + b'\0'*5000), 5003, 'Team.mp3', 'Team meeting', 'meeting')` returns an id; the row has status `uploaded`, `kind='meeting'`, `title='Team meeting'`; `audio_dir() / f'{id}.mp3'` exists with the same bytes and no `.part` files remain; one `jobs` row of kind `recording` with `{"recording_id": id}` in its `result` column.
  - `test_short_body_leaves_nothing`: `length=5003` but the reader gives 100 bytes → `ValueError`; no `recordings` row, no files in `audio_dir()`, no job.
  - `test_bad_names_and_types`: `'../../x.mp3'` is stored as `<id>.mp3` (the directory is untouched); `'notes.txt'` and `'a.exe'` raise `ValueError`; a `.mp3` whose first bytes are `b'MZ...'` raises `ValueError` (header sniff: ID3, MPEG frame sync, `ftyp` at offset 4, RIFF/WAVE, OggS, fLaC, EBML `\x1a\x45\xdf\xa3`, ADTS sync).
  - `test_size_limits`: `length=0` and `length > MAX_BYTES` raise `ValueError` before anything is created.
  - `test_delete_removes_audio_and_row`.
- [ ] **Step 2: Run** `python -m unittest tests.test_recordings -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** the table (`recordings(id INTEGER PRIMARY KEY, title TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'auto', status TEXT NOT NULL DEFAULT 'uploading', progress REAL NOT NULL DEFAULT 0, duration_s REAL NOT NULL DEFAULT 0, audio_name TEXT NOT NULL DEFAULT '', transcript_json TEXT NOT NULL DEFAULT '', result_json TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL)`) and `sage/recordings.py`. `save_upload`: validate name via `Path(name).name`, extension, `1 <= length <= MAX_BYTES`; insert the row (`uploading`); stream 1 MiB blocks into `<id>.<ext>.part`; require exact byte count; check the first 16 bytes with a private `_looks_like_audio(head, ext)`; rename to `<id>.<ext>`; set status `uploaded` and call `jobs.create(f'Recording: {title}', 'Transcribe and summarize this recording.', 'recording', json.dumps({'recording_id': id}))`. Any failure after the insert deletes the row and the `.part`/final file, then re-raises. Default title is the file stem.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `git add sage/db.py sage/recordings.py tests/test_recordings.py && git commit -m "Recordings: storage and streamed upload"`.

### Task 2: Transcribe and summarize pipeline

**Files:**
- Modify: `sage/recordings.py`, `sage/jobs.py` (`_run_job` dispatch and the `run_job` event exclusion list)
- Test: `tests/test_recordings.py` (new class `Pipeline`)

**Interfaces:**
- Consumes: Task 1 helpers; `voice.stt_available()`, `voice._load_stt()`, `voice._stt_lock`; `llm.chat(messages, timeout=..., max_tokens=..., background=True)`; `events.publish`.
- Produces:
  - `transcribe(path, on_progress) -> (segments, duration)` where `segments` is `[{'start': float, 'end': float, 'text': str}]` and `on_progress(fraction: float)` is called as segments arrive. Calls `model.transcribe(str(path), beam_size=1, vad_filter=True, condition_on_previous_text=False)` under `voice._stt_lock`. Raises `RuntimeError('Speech recognition is not installed. Run: pip install faster-whisper')` when `voice.stt_available()` is false.
  - `chunks(segments, words=CHUNK_WORDS) -> list[list[dict]]`: split on segment edges, never inside a segment, every segment in exactly one chunk, no empty chunks.
  - `stamp(seconds: float) -> str` (`'1:05'`, `'1:02:03'`).
  - `parse_result(reply: str) -> dict | None`: first `{...}` span as JSON, else `None`.
  - `run_job(job) -> None`: the whole pipeline (below); `jobs._run_job` calls it for `kind == 'recording'`.
- Result JSON saved in `recordings.result_json`: `{"kind": "meeting"|"lecture", "summary": str, "decisions": [{"text", "at"}], "action_items": [{"text", "owner", "at"}], "outline": [{"title", "points": [str], "at"}], "partial": bool}` where `at` is a stamp string.

- [ ] **Step 1: Write the failing tests** (class `Pipeline`; patch `recordings.transcribe` and `llm.chat`):
  - `test_chunks_split_on_segment_edges`: 10 segments of 300 words with `words=1000` → chunks of 3,3,3,1 segments, concatenation equals the input.
  - `test_stamp_formats`: `stamp(65) == '1:05'`, `stamp(3723) == '1:02:03'`, `stamp(0) == '0:00'`.
  - `test_meeting_run_saves_result_and_marks_done`: segments fake; `llm.chat` side effects: classification reply `{"kind":"meeting"}`, one bullet reply per chunk, a final JSON reply with summary, one decision, one action item → status `done`, `progress == 1`, `result['kind'] == 'meeting'`, `result['action_items'][0]['at']` is a stamp, and an event of kind `recording.ready` exists in `events.recent(0, 50)`.
  - `test_silent_audio_fails_cleanly`: `transcribe` returns `([], 12.0)` → status `failed`, `error` contains `No speech found`, no model call.
  - `test_bad_json_retries_once_then_falls_back`: final-pass replies `'not json'` twice → status `done`, `result['partial'] is True`, `result['summary']` is the raw text, `llm.chat` called twice for that pass.
  - `test_transcript_is_reused_after_an_interruption`: first run raises `llm.BackgroundInterrupted` at the first chunk summary; `transcript_json` is saved; the second run does not call `transcribe` again and finishes.
  - `test_missing_speech_recognition_fails_with_install_hint`.
  - `test_over_six_hours_is_refused`: `transcribe` returns duration `MAX_SECONDS + 1` → `failed`, message mentions 6 hours.
- [ ] **Step 2: Run** `python -m unittest tests.test_recordings.Pipeline -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the functions above. Pipeline in `run_job`: load the row; `status='transcribing'`; if `transcript_json` is empty, transcribe (progress = fraction × 0.5, saving it) and save `{'segments': [...], 'duration': d}` plus `duration_s`; fail on no speech or over `MAX_SECONDS`; `status='summarizing'`; if `kind == 'auto'`, one `llm.chat` classification on the first chunk (`{"kind":"meeting"|"lecture"}`; anything else → `lecture`); for each chunk one pass asking for bullets that each start with the `[m:ss]` of the segment they came from, using only the supplied text (progress = 0.5 + 0.4 × done/total); then one final pass that receives all bullets and returns the JSON of the Result schema for the kind (meeting: summary, decisions, action_items; lecture: summary, outline), with the instruction to use only what the bullets say and to keep their timestamps; on invalid JSON retry once, then fall back to `partial`. Save `result_json`, set `done`, publish `events.publish('recording.ready', f'Recording ready: {title}', summary[:240], 'success', {'recording_id': id})`. Catch `llm.BackgroundInterrupted` by letting it propagate (the job code already requeues); catch any other exception → `failed` with the message. In `jobs.py`: dispatch `kind == 'recording'` to `recordings.run_job(job)`, mark the job `completed` after a normal return, and add `'recording'` to the tuple that suppresses the generic `job.completed`/`job.failed` events.
- [ ] **Step 4: Run** `python -m unittest tests.test_recordings tests.test_core -v`. Expected: Task 1 and Pipeline tests PASS; `test_core` shows no new failures compared with `git stash` baseline.
- [ ] **Step 5: Commit** `git commit -am "Recordings: transcribe and summarize in passes"` (add new files explicitly).

### Task 3: HTTP routes (main server and phone gateway)

**Files:**
- Modify: `sage/server.py`, `sage/routes.py`, `sage/voice.py`
- Test: `tests/test_recordings.py` (new class `Routes`)

**Interfaces:**
- Consumes: Tasks 1–2; `planner.create_task(title, description='', assignee='user', project_id=None, kind=None, acceptance='')`.
- Produces main-server routes:
  - `GET /api/recordings` → `{'recordings': recordings.listing()}`; `GET /api/recordings/<id>` → the row with `transcript` (segments with `at` stamps) and `result` parsed (404-style `ValueError('Recording not found')` handled as the other routes do).
  - `GET /api/recordings/<id>/audio` with `Range: bytes=a-b` support (206 + `Content-Range`, `Accept-Ranges: bytes`); full 200 otherwise; `Content-Type` by extension.
  - `POST /api/recordings?name=<file>&title=<t>&kind=<k>` streamed upload via `recordings.save_upload(self.rfile, length, ...)`, handled before the JSON body is parsed (like `upload_engineering_asset`), returns `{'id': id}`.
  - `POST /api/recordings/<id>/delete` → `{'ok': True}`; `POST /api/recordings/<id>/plan` with `{'index': n}` → creates a planner task from `result.action_items[n]` (title = its text, description = `'From recording: <title> at <at>'`) and returns `{'task_id': ...}`.
- Produces gateway route: `POST /api/voice/phone/recording?name=&title=&kind=` handled in `voice.Handler.do_POST` before `_read_body` (path check first): `if not self._authorize_phone(): return`, then the same streaming save; responses `{'id': id}` 200, `{'error': ...}` 400/413.

- [ ] **Step 1: Write the failing tests** (class `Routes`; live `server.Handler` on an ephemeral port as in `tests/test_vscode.py` lines 459–480; for the gateway, the `voice.Handler` the same way with `config.PHONE_TOKEN` patched):
  - `test_list_and_get_after_upload`: POST an MP3-looking body with `Content-Length`, then GET list shows one row, GET item has `status` `uploaded`.
  - `test_range_request_returns_partial_content`: audio 1,000 bytes, `Range: bytes=100-199` → 206, 100 bytes, correct `Content-Range`.
  - `test_plan_button_creates_a_task`: a `done` recording with one action item → `POST .../plan` creates one planner task whose title is the action item text.
  - `test_delete_route`.
  - `test_phone_upload_needs_the_token`: no header → 403 and `audio_dir()` empty; wrong token → 403; right token → 200 with an id; with `PHONE_TOKEN` empty → 503.
  - `test_cross_site_upload_refused`: main-server POST with `Origin: https://evil.example` → 403.
- [ ] **Step 2: Run** `python -m unittest tests.test_recordings.Routes -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** GET list/item in `routes.get`; audio, upload, delete and plan in `server.py` (upload dispatch next to `/api/engineering/assets`, audio next to the code-files route); the gateway handler in `voice.py` placed at the top of `do_POST`. Add a small helper `recordings.view(recording_id)` for the item JSON (parses `result_json`, adds stamps to transcript segments) so `routes.py` stays thin.
- [ ] **Step 4: Run** the new tests plus `tests.test_security`. Expected: PASS.
- [ ] **Step 5: Commit** `git commit -am "Recordings: routes for the page, audio and phone upload"`.

### Task 4: Recordings page

**Files:**
- Create: `sage/static/recordings.js`
- Modify: `sage/static/index.html` (nav button, `page-recordings` section, script tag with `?v=recordings-1`), `sage/static/app.js` (the `pages` map entry `recordings:['Recordings','Minutes and summaries from phone recordings']` and a `loadPage` entry that calls `window.sageRecordings.load()`; bump the `app.js?v=` string), `sage/static/style.css` (small card styles reusing existing tokens), `sage/commands.py` (`_PAGES` aliases `'recordings': 'recordings'`, `'recording': 'recordings'`, `'meetings': 'recordings'`)
- Test: `tests/test_static_syntax.py` (existing, must stay green), `tests/test_presence_commands.py` (one alias test)

**Interfaces:**
- Consumes: Task 3 routes. Produces `window.sageRecordings = { load() }` and the page DOM.

- [ ] **Step 1: Write the failing test**: in `tests/test_presence_commands.py` `ShowMe`, `commands.handle('show me recordings')` publishes a `ui.navigate` event with page `recordings` (mirror the existing show-me test there).
- [ ] **Step 2: Run** it. Expected: FAIL.
- [ ] **Step 3: Implement** the page: header "Recordings" with an **Upload file** button (hidden file input accepting `audio/*,.m4a,...`; posts the raw file with `fetch('/api/recordings?name=...')`, shows progress via `XMLHttpRequest.upload.onprogress` because `fetch` cannot report it); a list of rows (title, kind badge, length, status text such as `Transcribing 40%` or `Summarizing 3/9`); a detail card for the open row with the summary, Decisions, Action items each with an **Add to planner** button, the Outline with timestamps, a collapsed Transcript (`<details>`), an `<audio controls preload="none">` with `src` of the audio route, and Delete (with a confirm). Poll `GET /api/recordings` every 3 s only while the page is active and a row is not `done`/`failed`; escape all text. A one-line consent reminder sits in the page header: "Recording other people is up to you; Sage never records by itself." Subscribe to the existing `recording.ready` event via the event stream already used by `presence.js` only for a toast (optional: skip if the bus helper is not exported; polling is enough).
- [ ] **Step 4: Run** `python -m unittest tests.test_static_syntax tests.test_presence_commands -v`. Expected: PASS. Then start Sage, open the page, upload a short WAV, and confirm the row appears (manual; report what was and was not checked).
- [ ] **Step 5: Commit** `git commit -am "Recordings: dashboard page"` (add `recordings.js`).

### Task 5: Shortcut guide, changelog, final check

**Files:**
- Modify: `VOICE-GUIDE.md` (new section "Send a recording from your iPhone"), `CHANGELOG.md` (one bullet under the current heading), `README.md` (one sentence pointing to the guide)

- [ ] **Step 1: Write the docs.** The guide section lists the Shortcut: receives Audio/Files from the Share sheet; **Ask for Input** (Text, optional title); **Get Contents of URL** `https://<pc>.<tailnet>.ts.net:8443/api/voice/phone/recording?name=<File Name URL-encoded>&title=<Provided Input URL-encoded>`, method POST, header `Authorization: Bearer <phone token>`, Request Body **File**; **Show Notification** "Sent to Sage". Note that the same Shortcut works from the Files app, that Voice Memos recordings are `.m4a`, and the 2 GB / 6 hour limits.
- [ ] **Step 2: Run the full suite** `python -m unittest discover -s tests` and compare failures with a baseline from `git stash` (pre-existing failures are expected; there must be none new).
- [ ] **Step 3: Commit and push** `git commit -am "Recordings: iPhone Shortcut guide and changelog" && git push origin main`.
