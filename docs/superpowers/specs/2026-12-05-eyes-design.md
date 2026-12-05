# Eyes (webcam awareness) and presence-based access — design

## Intent
Give Sage eyes: a USB webcam on the Kali PC. Sage notices what the user is doing (soldering, sketching, assembling), tells them when something looks wrong, offers ideas, and learns the user's patterns. It also knows whether Kyan is in the room, so the speaker can refuse full access to anyone else ("you are not Kyan, you only have limited access"). The user wants the heavy vision model used rarely, so OpenCV does the constant work.

## Goals
- Constant, cheap awareness with OpenCV only: is a face there, is it Kyan, is there sustained activity, has it stopped.
- The local vision model (`llm.describe_image`, `SAGE_VISION_MODEL`) looks only at a few chosen moments.
- Sage comments only when it sees a likely problem or has a real idea; it asks at most one learning question per activity.
- "I'm learning" (or "quiet for N minutes") silences every comment and question for at least an hour (default 60 minutes).
- Speaker requests get an access level: owner (full) or guest (limited, with a spoken "you're not Kyan").
- Everything stays on the Kali PC. No frame is ever written to disk or sent anywhere.

## Non-goals
- No video recording, no frame storage, no cloud, no remote viewing.
- No judging fine solder-joint quality (a desk webcam cannot); comments are hints, not inspections.
- No zones or object-specific detectors in version one (no "this rectangle is my bench").
- No face recognition of anyone but the owner. Other faces only count as "someone else".
- The dashboard (password protected) is not gated by the camera.

## Anti-goals
Sage nagging or interrupting focused work. A stranger or the TV getting full access. Any image leaving the machine. The camera or vision model slowing chat.

## Constraints
- Off by default: `SAGE_EYES=1` enables it, `SAGE_CAMERA_INDEX` picks the device (default 0).
- Adds `opencv-python-headless`; OpenCV's face detector (YuNet) and recognizer (SFace) ONNX files are downloaded once to a configured path (`SAGE_EYES_MODELS`).
- Vision looks run only when Sage is idle (`jobs.is_idle()`), like other background model work, and never while quiet.
- Face template is a small vector in Sage's settings, like the voiceprint. Enrolling and deleting it are explicit commands.
- Tests must run without a camera (synthetic frames, mocked capture).

## Approaches
1. **Change-triggered looking (chosen).** OpenCV runs constantly; the vision model is called only on triggers.
2. Look every 30 seconds. Rejected: keeps the 9B model busy and gives noisy comments.
3. Look only when asked. Rejected: not the always-aware helper the user wants.

## Design
- **Core** `sage/eyes.py`: a capture thread (about 2 frames a second, downscaled to 640 px wide, only the latest frame kept in memory), face detection and recognition, motion energy by frame differencing, and the state machine below. **Addon** `sage/addons/eyes/` registers the tools and the dashboard status route.
- **Presence** (debounced over about 3 samples): `owner`, `other` (a face that is not Kyan) or `nobody`. `eyes.presence()` is what the rest of Sage reads.
- **Activity:** `away` / `present` (face, little motion) / `active` (sustained motion, 20 s or more). Active becomes `paused` after 10 s of stillness, and `ended` after a longer stillness or leaving.
- **Vision looks, the only model use.** One frame, encoded in memory, goes to `llm.describe_image` with a task prompt:
  1. activity starts: "what is the person doing?" → a label (soldering, sketching, assembling, other);
  2. at a natural pause during an activity, at most every 10 minutes: "does anything look wrong?" or "what is being drawn, give ideas";
  3. activity ends (optional final check);
  4. the user asks ("what do you see?", "does this look right?").
  A global cap of 6 looks an hour (`SAGE_EYES_LOOKS_PER_HOUR`). The model must answer JSON `{label, issue, idea, question, confidence}`; low confidence says nothing.
- **Reacting:** the comment goes through `voice.announce()` (voice.py:452, which also holds items during sleep mode) when Kyan is in the room, otherwise a plain Telegram text (a new `telegram.notify_text`, since `notify_offer` needs an offer id and buttons). It does not go through `offers` or `offer_rule`. One comment per look, and not within 5 minutes of the previous one. Looks pass their own `system_prompt` to `llm.describe_image` (its default says "screenshot"), run on their own thread, and are skipped unless `jobs.is_idle()`.
- **Quiet mode:** tools `be_quiet(minutes=60)` (triggered by "I'm learning", "don't disturb me", "quiet") and `end_quiet`. While quiet: no comments, no questions and no vision looks. Presence tracking keeps running for the access gate. Default 60 minutes, minimum 60 when the phrase is "I'm learning".
- **Learning:** after an activity ends, store one short text memory (kind `observation`: label, rough duration, anything the user answered). Never an image. Sage asks at most one learning question per activity, only when not quiet.
- **Access gate** (speaker voice requests only, `sage/voice.py`). Today `gate()` (voice.py:258) only drops non-matching voices and only for the always-listening trigger; wake-word requests skip the voiceprint check. New behaviour, applied to both triggers: `gate()` returns `ok`, `guest` or a drop reason, and `_ask` (voice.py:1238) passes the guest flag into `converse`.
  - **Owner:** the voice matches the voiceprint (`VOICEPRINT_MIN`); or the score is borderline (between `SAGE_VOICEPRINT_BORDER`, default 0.40, and `VOICEPRINT_MIN`) and the owner's face is the only face present.
  - **Guest:** the voice does not match, or the score is borderline and another face is present. Wake-word requests are checked the same way, so a stranger who says "Sage" is a guest.
  - **No voiceprint enrolled but the face is:** owner face alone → owner; another face → guest; nobody seen → owner (as today). With neither enrolled, or eyes off, behaviour is exactly as today.
  - A guest hears "You're not Kyan, so I can only do limited things" (at most once a minute). **A guest request never enters `agent.respond`**, so the model never sees Kyan's profile, memories, projects, calendar or history, and no tool can run. Instead `voice.guest_reply(text, lang)` makes one plain `llm.chat` call with a fixed short system prompt (general conversation, arithmetic and the current time, which the prompt supplies; refuse anything about Kyan, his files, projects or home) and no tools. Nothing from a guest request is stored as memory.
- **Commands:** "Sage, learn my face" (enrol 5 samples over a few seconds), "forget my face", "stop looking" / "start looking" (camera off/on), "what do you see".
- **Dashboard:** camera status, presence state, current activity and quiet-until.

## Left to the builder
- Thresholds (face match, motion, the pause and stillness durations), the model download steps, device detection for the webcam, the exact delivery path for a spoken or Telegram comment, and the guest system prompt wording.
- The vision prompts and the JSON repair, following the tolerant JSON parsing used in `sage/prototype.py`.

## Calls I made (not the user's words)
Off by default; no zones in version one; quiet mode also pauses vision looks; a guest gets a bare model reply with no tools and none of Kyan's context (stronger than a tool allowlist, because the prompt itself holds private data); wake-word requests are gated too (a stranger saying "Sage" is a guest); a borderline voice score counts as owner only when the owner's face is the only one present; comments go to the speaker if Kyan is present, otherwise Telegram; 6 looks an hour.
