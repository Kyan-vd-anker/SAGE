# Always-listening speaker, answers only your English voice: design

## Intent
Talking to Sage should feel like talking to a person in the room: no wake word, it just answers when you talk to it, and stays silent when you talk to someone else. At home the family speaks Dutch and Kyan speaks English only to Sage, so the spoken language is the "is this for Sage" signal. Because other people could also say English words, only Kyan's own voice is answered.

## Goals
- The speaker sends any detected speech to Sage without a wake word (the wake word stays as a backup and always works).
- Sage drops Dutch (and any non-English or unclear) speech before it is turned into text. Nothing from it is stored or logged.
- Sage answers English speech only when it matches Kyan's enrolled voice.
- When unsure, answer (Kyan: not answering is worse than answering by mistake).
- Remove Dutch from the speaker/voice side of Sage.

## Non-goals
- Telling apart several enrolled people (one voice only for now).
- A quiet mode for English TV or calls (a likely later addition, not part of this).
- Removing Dutch parsing from reminders or the dashboard; this is the voice path only.
- Running language or voice recognition on the speaker itself.

## Anti-goals (a failure even if it works)
- Sage transcribing, saving or logging family Dutch conversation.
- Sage answering a guest's or the TV's English.
- Sage answering itself (its own voice picked up by the microphones).
- Ignoring Kyan because the voice check is too strict.

## Approaches considered
- **A. Language gate always on, plus a voice check.** Chosen by Kyan. Cheapest and matches how the household speaks.
- **B. Language gate plus a name/question check.** Quieter but ignores Kyan sometimes, which Kyan said is worse.
- **C. Language detection on the speaker.** Too heavy for the ESP32.
- Voice check variants: a voiceprint model on the server (chosen), or no voice check (Kyan asked for his voice only, so rejected).

## Design
1. **Firmware** (`firmware/esp32/main/sage_speaker.c`): capture and send speech when the AFE reports speech (VAD), not only after a wake word or in the 6-second follow-up. Keep the existing minimum length (0.67 s). Never trigger while the speaker is playing or in the moments right after (existing `speaker_active` and `suppress_wake_until_ms`). The request says it came without a wake word (`X-Sage-Trigger: vad`) so the server can treat it differently.
2. **Language gate** (`sage/voice.py`, before `transcribe`): detect the language of the audio with faster-whisper's language detection. For a VAD-triggered request, anything that is not English with decent confidence is dropped with a 204, nothing transcribed, stored or audited as text (the audit log records only that something was dropped, with no words). A wake-word request skips this gate.
3. **Voice check:** a small speaker-embedding model (ONNX, run with onnxruntime, which Piper already needs) turns the utterance into a voiceprint and compares it with Kyan's enrolled print. Match above a lenient threshold is answered; below it is dropped. The score is logged so the threshold can be tuned. A wake-word request skips this check too.
4. **Enrollment:** one command on Kali (`python -m sage.voiceprint enroll`) records a few spoken sentences through the speaker, averages them into one voiceprint and saves it with the other Sage data. Until enrolled, the voice check is off and only the language gate applies.
5. **Dutch removal on the voice path:** drop the Dutch speech replies, Dutch acknowledgement lines (`sage/ack.py`), Dutch word tables and language switching in `sage/voice.py`/`sage/voice_util.py`; voice replies are always English. `SAGE_VOICE_DEFAULT_LANG` stays but defaults to English only.
6. **Off switch:** `SAGE_VOICE_ALWAYS_ON=0` returns to wake-word only.

## Constraints
- Dependency: one ONNX voiceprint model file to download (about 25 MB). Needs Kyan's OK when it is time to download, and the source is named in the plan.
- Kali CPU: the language check must run before full transcription; voice check on short audio only.
- Privacy: dropped audio is never kept; only a counter and the voice-match score are logged.
- Tests use fixture audio and mocks; no network.

## Left to the builder
- Exact language-confidence and voice-match thresholds (start lenient, tune from logged scores).
- Which ONNX speaker model, and how Kyan's voice changes (cold, distance) are handled.
- How the firmware shows "heard but ignored" (ring state), if at all.
- Whether wake-word requests also refresh the stored voiceprint.
- Whether the acknowledgement feature (off by default) stays.
