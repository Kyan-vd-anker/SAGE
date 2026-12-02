# Always-Listening, English-Only, Your-Voice-Only Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The speaker listens without a wake word and Sage answers only English speech that matches Kyan's voice; Dutch is dropped untranscribed and removed from the voice path.

**Architecture:** The ESP32 sends any detected speech with a trigger header. `voice._ask` gates VAD-triggered requests: always-on switch, not while Sage is speaking, language check before transcription, then a voiceprint check from a new `sage/voiceprint.py`. Wake-word requests skip the gates. Dutch tables and Dutch language handling leave `voice.py`, `voice_util.py` and `ack.py`.

**Tech Stack:** Python stdlib, faster-whisper (already used), onnxruntime plus one ONNX speaker-embedding model (new file), ESP-IDF C firmware, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-02-always-listening-english-only-design.md`

## Global Constraints

- Wake-word requests always skip the language and voice checks.
- Dropped utterances are never transcribed, stored or logged as text; the audit row says only that something was dropped (`heard` empty).
- When unsure, answer: a missing or unloadable model, or no enrolled voice, disables that check instead of blocking.
- Voiceprint model is one ONNX file (about 25 MB). Do not download it without asking Kyan; the model path comes from `SAGE_VOICEPRINT_MODEL`.
- `SAGE_VOICE_ALWAYS_ON=0` makes the server drop every VAD-triggered request (204), restoring wake-word only.
- Voice replies are English only. Dutch stays in reminders and the dashboard.
- Tests use fixtures and mocks, no network. Commit on `main` (Kyan wants no feature branches).

## Review Focus

- A Dutch sentence said with the wake word is still answered (wake bypasses the gates).
- Sage's own voice arriving as a VAD request while it is speaking is dropped.
- Voice check with no enrolled voice or a missing model file answers instead of blocking.
- Dropped audio leaves no transcript in `voice_audit` or anywhere else.
- Very short, silent or noisy audio is still handled by the existing 204 checks before the new gates.

---

### Task 1: Settings and the language gate

**Files:**
- Modify: `sage/config.py` (voice section near `VOICE_STT_MODEL`, line ~144), `sage/voice.py` (`_ask`, new `detect_language`)
- Test: `tests/test_voice_gate.py`

**Interfaces:**
- Produces:
  - config: `VOICE_ALWAYS_ON` (`SAGE_VOICE_ALWAYS_ON`, default true), `VOICE_LANG_MIN` (float, `SAGE_VOICE_LANG_MIN`, default 0.5).
  - `voice.detect_language(pcm: bytes) -> tuple[str, float]`: 16 kHz mono s16le PCM in, `(language code, probability)` out, using the loaded faster-whisper model's language detection only (no transcription). Raises `RuntimeError` when faster-whisper is missing.
  - `voice.gate(trigger: str, pcm: bytes) -> str`: returns `'ok'`, `'off'` (always-on disabled), `'speaking'`, `'language'`, or `'voice'`. `trigger` is the `X-Sage-Trigger` header value; anything other than `'vad'` returns `'ok'` immediately.

- [ ] **Step 1: Write failing tests** in `tests/test_voice_gate.py`: `test_wake_requests_skip_every_gate` (`gate('wake', pcm)` is `'ok'` even with detection patched to Dutch), `test_vad_request_is_dropped_when_always_on_is_off`, `test_vad_request_is_dropped_while_sage_is_speaking` (patch the speaking counter so `voice._effective_ring()` is `'speaking'`), `test_dutch_and_unsure_audio_is_dropped` (detect returns `('nl', 0.9)`, `('en', 0.3)`), `test_english_passes` (`('en', 0.9)`), `test_detection_failure_answers` (detect raises `RuntimeError` → `'ok'`), `test_a_dropped_request_writes_no_text_to_the_audit_log` (calls the `_ask` path or `audit` helper with the drop and asserts `heard == ''`).
- [ ] **Step 2: Run** `python -m unittest discover -s tests -p test_voice_gate.py -v`. Expected: FAIL (names missing).
- [ ] **Step 3: Implement** the two config values, `detect_language` (reuse `_load_stt()` and `_stt_lock`; call the model's `detect_language` on the float32 array; the builder checks the installed faster-whisper return shape) and `gate`. Language drop applies only when detection succeeds.
- [ ] **Step 4: Wire into `_ask`** after the existing length/rms checks and before `transcribe`: read `X-Sage-Trigger` (default `'wake'`), call `gate`, on anything but `'ok'` call `audit('ask', 'dropped_' + reason, ip)` with no heard text and `return self._send(204)`.
- [ ] **Step 5: Run the tests.** Expected: PASS.
- [ ] **Step 6: Commit** `git add sage/config.py sage/voice.py tests/test_voice_gate.py && git commit -m "Voice: language gate for requests without a wake word"`

### Task 2: Voiceprint module

**Files:**
- Create: `sage/voiceprint.py`
- Modify: `sage/config.py` (`VOICEPRINT_MODEL` from `SAGE_VOICEPRINT_MODEL`, default empty; `VOICEPRINT_MIN` float from `SAGE_VOICEPRINT_MIN`, default 0.55)
- Test: `tests/test_voiceprint.py`

**Interfaces:**
- Produces:
  - `voiceprint.embed(pcm: bytes) -> list[float]`: runs the ONNX model; raises `RuntimeError` when the model path is empty, missing or unloadable.
  - `voiceprint.enrolled() -> bool`
  - `voiceprint.enroll(samples: list[bytes]) -> None`: mean of the embeddings, L2-normalised, saved as JSON in `config.DATA / 'voiceprint.json'`.
  - `voiceprint.score(pcm: bytes) -> float | None`: cosine similarity to the enrolled print; `None` when not enrolled or the model is unavailable.
  - `voiceprint.matches(pcm: bytes) -> bool`: `True` when `score` is `None` (fail open) or `>= config.VOICEPRINT_MIN`.

- [ ] **Step 1: Write failing tests** with `embed` patched to return fixed vectors: `test_not_enrolled_always_matches`, `test_enroll_then_same_voice_matches_other_voice_does_not` (orthogonal vectors), `test_missing_model_fails_open` (embed raises `RuntimeError` → `matches` is `True`, `score` is `None`), `test_enrolment_survives_a_restart` (reload from the saved file), `test_threshold_is_configurable`.
- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement.** Pure-Python cosine; the feature extraction the chosen model needs lives inside `embed` and is the builder's call; the first run logs the score for tuning via `voice._log`.
- [ ] **Step 4: Run to verify PASS.**
- [ ] **Step 5: Commit** `git commit -m "Voice: voiceprint module"`
- [ ] **Step 6 (needs Kyan's OK first):** ask which model file to download and from where, download it to the data folder, set `SAGE_VOICEPRINT_MODEL`, and run `embed` once on a real recording to confirm the ONNX input shape.

### Task 3: Voice check and enrolment in the request path

**Files:**
- Modify: `sage/voice.py` (`gate`, `_ask`, intents), `sage/voice_util.py` (one intent), `sage/voiceprint.py` (CLI `__main__`)
- Test: `tests/test_voice_gate.py`, `tests/test_voiceprint.py`

**Interfaces:**
- Consumes: `voiceprint.matches`, `voiceprint.enroll`, `voiceprint.enrolled`.
- Produces:
  - `voiceprint.start_enrollment(count: int = 5) -> None` and `voiceprint.add_sample(pcm: bytes) -> int`: returns samples still needed; when it reaches 0 the voiceprint is saved. State is a settings row (`memory._setting('voiceprint_enroll_left')` and a samples file in the data folder) so the CLI process and the server share it.
  - `python -m sage.voiceprint enroll` calls `start_enrollment`; the spoken intent "learn my voice" does the same.
  - `gate` now returns `'voice'` for a VAD request whose `voiceprint.matches(pcm)` is `False`.

- [ ] **Step 1: Write failing tests:** `test_vad_request_from_another_voice_is_dropped`, `test_vad_request_with_no_enrolled_voice_passes`, `test_enrolment_collects_five_samples_then_enrols`, `test_an_enrolment_utterance_is_not_answered_as_a_question` (the reply is "Sample 2 of 5. Say another sentence." style text and no agent call is made, patch `converse`).
- [ ] **Step 2: Run to verify FAIL.**
- [ ] **Step 3: Implement** the voice branch in `gate` (after language), `start_enrollment`/`add_sample`, the `__main__` CLI, the "learn my voice" intent in `voice_util.match_intent` and its handler, and in `_ask`: while enrolment is pending, any request that reaches the point after transcription's language check (wake word or VAD from English speech) is stored as a sample and answered with the progress line instead of going to `converse`.
- [ ] **Step 4: Run all voice tests** (`python -m unittest discover -s tests -p "test_voice*.py"`). Expected: new tests PASS; the only failure is the speaker-acknowledgement test that already failed before this work.
- [ ] **Step 5: Commit** `git commit -m "Voice: voice check and enrolment"`

### Task 4: Remove Dutch from the voice path

**Files:**
- Modify: `sage/voice.py` (`_WORDS` and the other `nl` tables near lines 357-513 and 630-633, `lang` handling near lines 338, 609, 650, 1093, 1242, `_spoken_error`, the `--lang` choice at line 1306), `sage/voice_util.py` (`guess_lang`), `sage/ack.py`, `sage/config.py` (`VOICE_LANGS`, `VOICE_PIPER_VOICES`), `VOICE-GUIDE.md`
- Test: existing `tests/test_voice.py`, `tests/test_ack.py` (update Dutch assertions)

**Interfaces:**
- Produces: `voice.transcribe(pcm) -> (text, 'en')` always English-only decoding (`language='en'`); every spoken string has a single English value; `ack.pick(text, lang)` keeps its signature and returns English only.

- [ ] **Step 1: Update existing tests first** so they expect English-only replies (Dutch cases deleted, not skipped); add `test_replies_are_always_english` asserting `voice.converse`'s language is `'en'`. Run them and confirm the Dutch-dependent ones FAIL for the right reason.
- [ ] **Step 2: Implement:** collapse each `{'en': ..., 'nl': ...}` table to the English string, delete the Dutch Piper voice setting, make `guess_lang` return `'en'`, and let `transcribe` decode with `language='en'`. Keep function signatures with a `lang` parameter so callers do not change in this task.
- [ ] **Step 3: Run** `python -m unittest discover -s tests` and compare with the baseline of known failures. Expected: no new failures.
- [ ] **Step 4: Commit** `git commit -m "Voice: English only"`

### Task 5: Firmware trigger, docs

**Files:**
- Modify: `firmware/esp32/main/sage_speaker.c` (trigger condition near line 887; `new_client` around line 262 for the header), `VOICE-GUIDE.md`, `README.md`, `CHANGELOG.md`
- Test: build with `idf.py build` (see note)

**Interfaces:**
- Produces: header `X-Sage-Trigger: wake|vad` on `/api/voice/ask`; the device starts a capture on `VAD_SPEECH` when not `speaker_active`, as well as on the wake word.

- [ ] **Step 1: Implement** a `static volatile bool capture_triggered_by_vad`, set in the AFE loop before `capture_after_wake`; add `X-Sage-Trigger` to the request in `new_client` for `/api/voice/ask`; extend the trigger condition at lines 887-889 to `wakeup_state == WAKENET_DETECTED || result->vad_state == VAD_SPEECH` (the existing `speaker_active` check at line 880 and `suppress_wake_until_ms` already keep it quiet during and just after playback; keep them).
- [ ] **Step 2: Build.** In a Command Prompt: `set PYTHONUTF8=1` then `idf.py build`. Expected: "Project build complete".
- [ ] **Step 3: Document** the new behaviour, `SAGE_VOICE_ALWAYS_ON`, `SAGE_VOICE_LANG_MIN`, `SAGE_VOICEPRINT_MODEL`, `SAGE_VOICEPRINT_MIN`, and the "learn my voice" step in README, VOICE-GUIDE and the CHANGELOG `Unreleased` section (keep the file's line endings).
- [ ] **Step 4: Commit** `git commit -m "Voice: speaker sends speech without a wake word"`
- [ ] **Step 5 (needs the real speaker):** flash, say "Sage, learn my voice", give five sentences, then talk without the wake word in English, in Dutch, and while Sage is speaking; tune `SAGE_VOICE_LANG_MIN` and `SAGE_VOICEPRINT_MIN` from the logged scores.
