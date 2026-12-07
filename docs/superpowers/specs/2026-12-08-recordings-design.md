# Recordings: minutes and summaries from phone audio

## Intent
You record a meeting or lecture on your iPhone. With one tap in the Share sheet it reaches Sage, which transcribes it, summarizes it in several passes, and shows the result on a **Recordings** page in the dashboard. Later the same upload endpoint takes audio from the wearable.

## Goals
- One tap after recording sends the file from Voice Memos (or any audio file) to Sage over Tailscale, with no length limit that matters (cap 2 GB, 6 hours).
- A Recordings page lists every recording with live status (uploaded, transcribing 40%, summarizing 3/9, done, failed) and the result.
- Result for any recording: a short summary, and a transcript with timestamps behind a fold. For a meeting: decisions and action items. For a lecture: an outline of the main points with timestamps, so you can jump to the audio moment and check it.
- Action items have an "Add to planner" button.
- Everything stays on your machine: local faster-whisper and the local model. No cloud.

## Non-goals
- Live transcription while recording; speaker names ("who said what"); translation; the wearable itself; sending automatically with no tap (iOS cannot watch Voice Memos).

## Anti-goals (a failure even if it technically works)
- A summary that states things nobody said. Every outline point and decision carries a timestamp, and the prompt says to use only the transcript.
- A lost recording: a restart or an interrupted upload must never delete finished audio or leave a recording stuck forever.

## Constraints from what exists
- The phone already reaches the voice gateway (`SAGE_PHONE_TOKEN`, Tailscale Serve, `/api/voice/phone/*`). The gateway's `_read_body` reads the whole body into memory, so recordings need a streaming path written to disk.
- `faster-whisper` is the only speech-to-text, with `SAGE_STT_MODEL` (default `small`) on CPU. It takes minutes per hour of audio, so this must be a background job.
- The model's prompt window is `MAX_NEW_INPUT_TOKENS` (default 8192 tokens), so a long transcript must be split, summarized in parts, then merged.
- Jobs already run through `jobs.py` (`jobs.create`, `_run_job`, kinds such as `session_summary`).

## Approaches considered (my calls, for you to veto)
1. **Upload to the voice gateway, process in the existing job queue (chosen).** Reuses the phone token, Tailscale route and job worker. Least new moving parts.
2. A separate recordings service with its own port and worker. Cleaner isolation, but a second thing to run, expose and secure.
3. Telegram as the transport. Rejected: bot downloads are capped (8 MB in Sage, 20 MB by Telegram), so lectures do not fit.

## Design
**Upload (two doors, one saver).**
- Phone: `POST /api/voice/phone/recording?name=<title>&kind=auto|meeting|lecture` on the voice gateway, `Authorization: Bearer <SAGE_PHONE_TOKEN>`, raw audio body. The body is streamed in 1 MB blocks to `data/recordings/<id>.<ext>.part`, renamed when the length matches, and the request is refused above 2 GB. Returns `{id}` at once.
- Dashboard: `POST /api/recordings` on the main server (login cookie, `Origin` check applies) takes the same streamed upload from an "Upload file" button.
- Accepted types by extension and header sniff: m4a, mp3, wav, aac, ogg, opus, flac, webm, mp4. Anything else is refused.

**Storage.** New table `recordings(id, title, kind, status, progress, duration_s, audio_name, transcript_json, result_json, error, created_at, updated_at)`. `status` is `uploaded | transcribing | summarizing | done | failed`. Audio stays on disk until you delete the recording; deleting removes the audio, transcript and result.

**Processing (one job per recording, kind `recording`).**
1. Transcribe the file with faster-whisper, keeping segments with start and end times. `progress` is the time reached divided by the duration. If speech recognition is missing, the recording ends as `failed` with an install message.
2. Cut the transcript into parts of about 2,500 words on segment edges. Summarize each part to bullets with timestamps.
3. Merge the part summaries into the final result. For a meeting: summary, decisions, action items (text, owner if said, timestamp). For a lecture: summary and outline sections with timestamps. `kind=auto` picks one with a single cheap classification pass on the first parts.
4. Result is saved as JSON; `status` becomes `done`. Sage publishes an event, so the page and the presence orb can show "Recording ready".
- A restart while `transcribing` or `summarizing` puts the job back in the queue; transcription restarts from the start (simple and safe).
- Every model pass uses the background lane, so chat stays responsive.

**Page.** New nav item **Recordings** and `sage/static/recordings.js`, in the existing dashboard style. Rows poll `GET /api/recordings` every 3 seconds while anything is running. Opening a row shows the sections above, the transcript fold, the audio player (streamed from `GET /api/recordings/<id>/audio`), delete, and "Add to planner" per action item (calls the existing planner task create).

**iPhone Shortcut (documented, not shipped).** `VOICE-GUIDE.md` gets steps for a Share-sheet Shortcut: accept audio files, ask for a title (optional), **Get Contents of URL** POST to the gateway URL with the phone token, show "Sent to Sage". The guide also covers sending from the Files app.

## Risks and calls to check
- Transcription speed depends on your CPU. `small` on CPU may take about as long as the recording. A faster model is a setting (`SAGE_STT_MODEL`), not a code change.
- **Consent.** Recording other people is your responsibility. Sage never records by itself, and the page header shows a one-line reminder.
- Quality of summaries from the local 7B model is untested. The timestamps are what keep it honest.
- My call: one upload cap of 2 GB and 6 hours. Larger files are refused with a clear message.

## Left to the builder
File naming, exact chunk sizes, prompt wording, the CSS, and the polling/event details, within the design above.
