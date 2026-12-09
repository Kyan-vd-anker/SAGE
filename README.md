# Sage

**A local-first home-lab assistant that plans your projects, does the work, and draws the schematics and 3D models. Everything runs on your own machine.**

Sage runs on your own hardware (a Linux box or a Windows PC), talks to a local model through [Ollama](https://ollama.com) or llama.cpp, and keeps everything in one SQLite file. No cloud account, no JavaScript build step, no Python packages needed for the core. The dashboard is plain HTML, CSS and JS.

## What it does

- **Plans and does project work on its own.** Give it a goal and it breaks it into tasks, works through them when it is idle, checks each result against acceptance criteria, and shows progress on a [Kaneo](https://kaneo.app) board. Mark a project **autonomous** and it never hands you a task or asks you a question: it records its assumptions, redoes failed work and keeps going. Deadlines come from the due dates you set in Kaneo, and Sage warns when a project is at risk.
- **Draws electronics schematics.** Describe a circuit and get a clean SVG with right-angle wires that route around the parts ([Schemdraw](https://schemdraw.readthedocs.io)).
- **Builds 3D models.** Describe a part and it writes a short [claykit](https://github.com/OuterSpacee/claykit) script, builds it, checks the geometry (closed solid, exact dimensions, your own `assert` lines), looks at a four-view render and fixes errors on its own.
- **Listens and talks.** Voice from your phone or a small ESP32 wearable, a wake word, and replies spoken by room.
- **Records meetings and lectures.** Send audio from your iPhone, get a transcript, minutes with action items, or a lecture outline, all processed locally.
- **Knows your workshop.** Bench notes, a parts inventory ("how many 10k resistors do I have?"), a printer connection (OctoPrint and Klipper), a webcam that notices what you are doing, and a daily brief on Telegram.
- **Stays yours.** Plugins run only after you approve them, and your data stays in the folder you run it from.

![Sage demo](docs/images/demo.gif)

| Planner | Projects |
| --- | --- |
| ![Planner](docs/images/planner.png) | ![Projects](docs/images/projects.png) |

![Schematic](docs/images/schematic.png)

## Quick start

**Easy install.** On Kali, Debian or Ubuntu (systemd), one line installs Sage into `~/SAGE`, sets it up and starts it at boot:

```bash
curl -fsSL https://raw.githubusercontent.com/Kyan-vd-anker/SAGE/main/install.sh | bash
```

On Windows 11, download the repository ZIP, unzip it, and double-click `install-sage-windows.bat`. It installs Git, Python, Ollama, Node.js and claykit with winget if they are missing, and downloads the models. Then start Sage with `start-sage.bat` and open http://127.0.0.1:8000. Manual steps:

```bash
git clone https://github.com/Kyan-vd-anker/SAGE.git
cd SAGE
ollama pull qwen2.5-coder:7b   # and the chat model named in the README below
python -m sage                 # then open http://127.0.0.1:8000
```

Details for Windows, Kali and Debian (systemd service that starts at boot), the model lanes and every optional feature are below. Sage is built for a home lab: it is a personal project that has grown a lot, so expect rough edges, and open an issue if something does not work.

## Status

Active, one maintainer, tested mostly on Windows and Kali Linux. See the [changelog](CHANGELOG.md) for what changed recently. Contributions and bug reports are welcome. Please do not send real credentials or personal data in issues.

## License

[MIT](LICENSE)

---

## About

Sage is a local-first personal assistant built around the Ollama installation on this machine. It uses `deepseek-r1:7b` for ordinary chat and `qwen2.5-coder:7b` for coding requests by default, stores state in SQLite, and serves a small browser dashboard without requiring a JavaScript build step or Python packages.

## Run it

1. Make sure Ollama is running (`http://127.0.0.1:11434`) and `ollama list` includes `deepseek-r1:7b` and `qwen2.5-coder:7b`. Install either with `ollama pull deepseek-r1:7b` and `ollama pull qwen2.5-coder:7b`.
2. From this folder, run `python -m sage`.
3. Open <http://127.0.0.1:8000>.

For the Sage dashboard currently configured on port 8001, double-click [`start-sage.bat`](start-sage.bat) and keep its window open while using Sage, then open <http://127.0.0.1:8001>. If Sage is already running, use that existing server rather than starting a second copy.

The first run creates `data/sage.db`, `data/vault/`, and `data/workspace/`. Set `SAGE_HOST`, `SAGE_PORT`, `SAGE_VOICE_HOST`, `SAGE_VOICE_PORT`, `OLLAMA_URL`, `SAGE_MODEL`, `SAGE_CODING_MODEL`, `SAGE_DB`, `SAGE_VAULT`, `SAGE_WORKSPACE`, `SAGE_WAKE_WORD`, and `SAGE_WEB_SEARCH_ENABLED` to override defaults. `SAGE_MODEL` selects the ordinary-chat model; `SAGE_CODING_MODEL` selects the coding model. The dashboard binds to localhost by default. For a LAN speaker, bind only the voice gateway with `SAGE_VOICE_HOST=0.0.0.0`, allow-list the device IP, and configure `SAGE_VOICE_SECRET`; do not expose the dashboard or voice port to the public internet. See [VOICE-GUIDE.md](VOICE-GUIDE.md). Meetings and lectures recorded on your phone can be sent to the Recordings page for minutes and summaries (same guide).

### Dashboard password

Set `SAGE_PASSWORD` (put it in the git-ignored `start-sage.local.bat`, or the systemd override on Kali) and the dashboard shows a login page; the session cookie lasts 30 days and five wrong tries lock that IP for 5 minutes. Without it there is no login. Devices listed in `SAGE_LOGIN_EXEMPT_IPS` (empty by default; add the wall display's IP here) skip the login, and the Home Assistant and iPhone Shortcut endpoints keep using their own bearer tokens. Loopback requests (including Tailscale Serve) always need the login. Use HTTPS (Tailscale Serve) when reaching Sage from other devices.

### Model lanes

Sage uses three Ollama models. The **fast lane** (`qwen2.5:3b`, `SAGE_FAST_MODEL`) answers greetings, simple questions, clarifications and confirmations. The **deep lane** (`qwen2.5-coder:7b`, `SAGE_DEEP_MODEL`) takes code, tool calls, messages over `SAGE_ROUTER_LONG_INPUT_CHARS` (1500) characters and background planning or research. The **reasoning lane** (`deepseek-r1:7b`, `SAGE_REASONING_MODEL`) takes math, physics and trade-off discussions. Pull them with `ollama pull qwen2.5:3b`, `ollama pull qwen2.5-coder:7b` and `ollama pull deepseek-r1:7b`. The old `SAGE_MODEL` and `SAGE_CODING_MODEL` names still work and override the defaults.

Interactive chat and VS Code requests use the lane settings `SAGE_THINK_FAST` (off by default), `SAGE_THINK_DEEP` (off), and `SAGE_THINK_REASONING` (on). Thinking-enabled requests reserve at least 2,048 output tokens when a caller sets a smaller limit, leaving room for the final answer. If an Ollama model rejects the `think` option, Sage retries without it. Set `SAGE_THINK_FAST=0` in the Sage service environment to keep greetings and simple chat direct.

### llama.cpp disk-backed prompt snapshots (optional)

Ollama remains the default backend. To use llama.cpp, Sage can send chat and tool requests to one local `llama-server` model and persist that server slot's exact KV/prompt state as `data/kv-cache/sage-session.bin`. The server must use `--slot-save-path` pointing to the same directory; Sage restores the file on startup and saves it after successful foreground replies. This is a whole-slot session snapshot, not independently reusable KV for each saved fact, and it does not increase the model's actual context limit. The snapshot can contain private prompt-derived state; the launcher creates its directory with owner-only permissions.

In llama.cpp mode, semantic-memory capture and retrieval are off by default. Existing SQLite records are not deleted. Sage instead includes up to 12 recent chat exchanges by default so the saved slot can continue the same prompt; adjust this with `SAGE_CHAT_TURNS` and `SAGE_CHAT_HISTORY_CHARS`. Document-Q&A calls do not write their content to the persistent slot snapshot.

On Kali, build a CPU-capable `llama-server` and obtain a compatible GGUF model. A CPU build can be made with:

```
sudo apt install -y git cmake build-essential
git clone --depth 1 https://github.com/ggml-org/llama.cpp.git ~/llama.cpp
cmake -S ~/llama.cpp -B ~/llama.cpp/build -DCMAKE_BUILD_TYPE=Release
cmake --build ~/llama.cpp/build --config Release -j6 --target llama-server
```

Copy the included [llama.env.example](llama.env.example) to `~/.config/sage/llama.env`, edit the placeholder paths, and choose a context size. A 32K starting point is safer on a 16 GB machine; Sage and the llama.cpp service must use the same `SAGE_NUM_CTX`.

```bash
mkdir -p ~/.config/sage
cp ~/SAGE/llama.env.example ~/.config/sage/llama.env
nano ~/.config/sage/llama.env
```

Install and start the provided user service:

```
mkdir -p ~/.config/systemd/user ~/.config/sage
cp ~/SAGE/scripts/sage-llama-server.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now sage-llama-server.service
```

Then configure Sage with `systemctl --user edit sage.service`:

```
[Unit]
Requires=sage-llama-server.service
After=sage-llama-server.service

[Service]
Environment=SAGE_LLM_BACKEND=llama_cpp
Environment=SAGE_LLAMA_CPP_URL=http://127.0.0.1:8080
Environment=SAGE_LLAMA_CPP_MODEL=sage
Environment=SAGE_LLAMA_CPP_CACHE_DIR=/home/kyan/SAGE/data/kv-cache
Environment=SAGE_NUM_CTX=32768
Environment=SAGE_SEMANTIC_MEMORY=0
Environment=SAGE_OLLAMA_KEEP_ALIVE=0
```

Run `systemctl --user daemon-reload && systemctl --user restart sage.service` after editing. Set `SAGE_LLAMA_CPP_SERVER_BIN` if `llama-server` is not on `PATH`. By default this uses one loaded GGUF model for every Sage chat lane; the optional setup below routes the fast lane to a second server. Ollama remains available for vision and embeddings. On a 16 GB Ryzen 5 5600G system inference is CPU-bound, and multiple loaded models or a 64K context can consume substantial RAM and be slow. Start with a 16K context for multi-model routing and monitor memory; if it swaps heavily, use the single-model setup instead. The disk snapshot only speeds up reuse of an unchanged prompt prefix; restoring or writing a large snapshot also costs I/O and is not guaranteed to beat recomputation.

#### Route fast, coding and reasoning to the three model lanes

The provided Ollama blobs can be used as GGUF files if they have the `GGUF` header and llama.cpp supports their architecture. The 4B fast model runs on its own server; coding and reasoning share the same 9B weights on the main server. This requires two loaded models, not three, but may still be tight on 16 GB RAM.

1. Copy the Ollama 9B blob to a readable file after checking its header and available disk space. Replace the example hash if your Ollama manifest points to a different blob:
   ```
   blob=/usr/share/ollama/.ollama/models/blobs/sha256-02d45dc1cf451ba2475ac33b301c2dd8f985abe4c182ce04a1f2f5bf0260278d
   sudo head -c 4 "$blob" | od -An -tc
   df -h ~/models
   ```
   Continue only if the header prints `G G U F`; then copy it and make only the copy readable by your Sage user:
   ```
   sudo cp --reflink=auto "$blob" "$HOME/models/sage-9b-local.gguf"
   sudo chown "$(id -un):$(id -gn)" "$HOME/models/sage-9b-local.gguf"
   chmod 600 "$HOME/models/sage-9b-local.gguf"
   ```
   Do not change permissions on Ollama's original blob.
2. Edit `~/.config/sage/llama.env`: point `SAGE_LLAMA_CPP_MODEL_PATH` at `/home/<user>/models/sage-9b-local.gguf`, use port `8080`, set `SAGE_LLAMA_CPP_CACHE_DIR=/home/<user>/SAGE/data/kv-cache-deep`, and set `SAGE_NUM_CTX=16384`.
   Optional speed-up: set `SAGE_LLAMA_CPP_DRAFT_MODEL_PATH` to the 3B GGUF in this file (see the comments in `llama.env.example`). The 9B then drafts-and-verifies with the 3B (speculative decoding): same answers, usually noticeably faster. Both must be the same model family; it costs a little extra RAM.
3. Configure the fast server:
   ```
   cp ~/SAGE/llama-fast.env.example ~/.config/sage/llama-fast.env
   nano ~/.config/sage/llama-fast.env
   ```
   Replace the paths, keep its model path at `sage-fast-local.gguf`, and leave its port at `8081`. Install and enable its service:
   ```
   cp ~/SAGE/scripts/sage-llama-fast.service ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user enable --now sage-llama-fast.service
   ```
4. In `systemctl --user edit sage.service`, require both server units and set:
   ```
   [Unit]
   Requires=sage-llama-server.service
   Requires=sage-llama-fast.service
   After=sage-llama-server.service
   After=sage-llama-fast.service

   [Service]
   Environment=SAGE_LLM_BACKEND=llama_cpp
   Environment=SAGE_LLAMA_CPP_URL=http://127.0.0.1:8080
   Environment=SAGE_LLAMA_CPP_MODEL=sage-deep
   Environment=SAGE_LLAMA_CPP_CACHE_DIR=/home/<user>/SAGE/data/kv-cache-deep
   Environment=SAGE_LLAMA_CPP_FAST_URL=http://127.0.0.1:8081
   Environment=SAGE_LLAMA_CPP_FAST_MODEL=sage-fast
   Environment=SAGE_LLAMA_CPP_FAST_CACHE_DIR=/home/<user>/SAGE/data/kv-cache-fast
   Environment=SAGE_LLAMA_CPP_FAST_CACHE_FILE=sage-fast-session.bin
   Environment=SAGE_NUM_CTX=16384
   Environment=SAGE_SEMANTIC_MEMORY=0
   Environment=SAGE_OLLAMA_KEEP_ALIVE=0
   ```
   Replace `<user>` with your Linux username and keep each server's cache directory in sync with its environment file. Run `systemctl --user daemon-reload && systemctl --user restart sage.service`.

The status page should show `sage-fast` for Fast and `sage-deep` for Coding and Reasoning. If either server fails, inspect its journal with `journalctl --user -u sage-llama-fast.service -n 80 --no-pager` or `journalctl --user -u sage-llama-server.service -n 80 --no-pager`.

### Speaking while writing, first-token time, and replies by room

Plain chat answers on the speaker start playing as soon as the first sentence is written (`SAGE_VOICE_STREAM=0` turns this off). Answers that use tools, code or reasoning notes are still spoken after they finish. The header chip and the sidebar show the average tokens per second and the average time to first token (warm replies only). With BLE presence on, timers and reminders are not also sent to Telegram while the beacon is in the speaker's room (`SAGE_SPEAKER_ROOM`, default `bedroom`); in any other room, or when away, they go to Telegram as before. Alarms always ring on the speaker. Send `/where` to the Telegram bot to see which room Sage thinks you are in.

### Studio (LaTeX, documents and sheets)

The **Studio** page is an editor where Sage reads along. Choose LaTeX, Document (Markdown-style text with a preview and Word import/export) or Sheet (formulas, Excel and CSV import/export). After every N new lines (default 5, set at the top; for sheets, N changed rows) Sage checks what you just wrote. Fast local checks (unclosed environments, missing labels, `_` outside math, repeated words, sheet errors, SUM ranges that stop short) run first, then a model looks for the rest. Notes appear in the right-hand panel and highlight the line; **Apply** puts a suggested fix in place. With the speaker setting on, serious notes are also spoken, but only while your beacon is in the speaker's room, at most one every 45 seconds. Set `SAGE_STUDIO_MODEL` to choose the reviewing model (default: fast lane for documents, coding lane for LaTeX and sheets). **Compile PDF** needs a LaTeX engine on the Sage machine: `sudo apt install texlive-latex-recommended texlive-latex-extra` (compiled without shell escape, in a temporary folder). Documents are stored in Sage's database.

### Faster first token (optional)

You can store Sage's fixed system prompt and tuned settings inside the Ollama models instead of resending them with every request: run `python scripts/build-models.py` from the SAGE folder. It builds `sage-fast`, `sage-coder` and `sage-reason` (using the configured `SAGE_NUM_CTX` and lane-specific temperatures), then tests that each one knows the stored prompt. To only generate the three Modelfiles without contacting Ollama, run `python scripts/build-models.py --write-only`; the files are written to the ignored `modelfiles/` folder. Switch Sage over by setting `SAGE_FAST_MODEL=local/sage-fast`, `SAGE_DEEP_MODEL=local/sage-coder` and `SAGE_REASONING_MODEL=local/sage-reason`, then restart. Sage detects these names and sends only the changing text (date, memories) per request. Remove the three settings to go back. Re-run the script whenever the prompt in `sage/agent.py` changes.

### Install or update on Windows

Double-click [`install-sage-windows.bat`](install-sage-windows.bat); enter the folder containing your existing SAGE installation, or press Enter to use the current folder. Missing Git, Python, Ollama, and the default Ollama models are installed/downloaded when possible through `winget`. Close the SAGE window before updating. It preserves `data/`, `start-sage.local.bat`, user-added plugin files, and credentials/databases. Updates to a Git checkout require a clean working tree. To update source only, run `.\scripts\install-update-windows.ps1 -InstallPath "C:\path\to\SAGE" -SkipDependencies` from PowerShell. See [UPDATE.md](UPDATE.md) for details.

## Trigger a briefing from an iPhone Shortcut

Sage can record that you are awake and immediately create the morning brief when an iPhone Shortcut calls `POST /api/shortcuts/awake`. The response contains the brief in its `answer` field; the Shortcut can speak it aloud. This endpoint is disabled until `SAGE_SHORTCUT_TOKEN` is configured and requires that bearer token. Keep Sage on localhost and access it through Tailscale Serve; do not expose the unauthenticated dashboard or API to the public internet.

On the Sage computer, generate a private token with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. For the Kali systemd user service, run `systemctl --user edit sage` and add:

```
[Service]
Environment="SAGE_SHORTCUT_TOKEN=your-generated-token"
```

Save the override, then run `systemctl --user restart sage`. Keep the token private. In the iPhone Shortcuts app, create a shortcut with these actions:

1. **Get Contents of URL**: use the HTTPS Tailscale Serve address for your Sage computer, followed by `/api/shortcuts/awake`.
2. Set the method to **POST**, add the header `Authorization` with value `Bearer your-generated-token`, and set the request body to **JSON** containing `{}`.
3. Add **Get Dictionary Value**, select the `answer` value from the response, then add **Speak Text**.

Sign in to Tailscale on the iPhone and keep Sage's Tailscale Serve route active. Each successful call records a `user.awake` event, adds the generated morning brief to Sage chat, and returns that same brief to Shortcuts. The morning brief uses Sage's calendar, reminders, tasks, and work plan data.

## Install on Kali Linux and start at boot

The installer installs Sage's required Kali packages, creates a virtual environment that can also use those system packages, installs Schemdraw there, and points the systemd user service at that environment. This avoids installing Python packages into Kali's externally managed system Python. Engineering-property calculations work with Sage's built-in approximations; optional CoolProp support can improve them when available. Phone speech recognition remains optional and uses the separate `faster-whisper` environment described below. Ollama provides the local language models.

1. Install Git, then install Ollama using its official Linux instructions:
   ```
   sudo apt update
   curl -fsSL https://ollama.com/install.sh | sh
   ```
   Review the Ollama installation instructions at <https://ollama.com/download/linux> if you prefer not to use its install script.
2. Download Sage or copy this project folder to the Kali PC. In a terminal, change into the project directory.
3. Start Ollama and download Sage's default chat models:
   ```
   sudo systemctl enable --now ollama
   ollama pull qwen2.5:3b
   ollama pull qwen2.5-coder:7b
   ollama pull deepseek-r1:7b
   ollama pull qwen3.5:9b
   ```
   For semantic memory search, also run `ollama pull nomic-embed-text`.
4. Install and start Sage's per-user systemd service:
   ```
   bash scripts/install-kali.sh
   ```
   The installer installs or updates required Debian packages before enabling systemd lingering for your user, so Sage starts after boot even before you log in. It starts on `127.0.0.1:8000`; open <http://127.0.0.1:8000> on the Kali PC. Later `update-kali.sh` runs also refresh the venv and keep the service pointed at it.
   The default 64K context may use several GB of RAM/VRAM. If Ollama runs out of memory or becomes too slow, run `systemctl --user edit sage.service`, add `[Service]` and `Environment=SAGE_NUM_CTX=32768`, then run `systemctl --user daemon-reload` and `systemctl --user restart sage`.

### Updating without losing data

For the one-time move from a copied folder or ZIP into a Git checkout, and the safe update workflow after that, follow [UPDATE.md](UPDATE.md). On Kali, later releases are installed with `bash scripts/update-kali.sh`. It stops the Sage service, archives the local `data/` folder, updates source using a fast-forward-only Git pull, checks Python syntax, and brings the service back up. The SQLite database, memories, projects, notes, and workspace files are not replaced by a code update. Data and credentials are excluded from releases.

Windows release publishing is documented in [UPDATE.md](UPDATE.md). Run `scripts/publish-release.ps1` after changes to update the version and changelog, create a tagged release commit, and push it to the SAGE GitHub repository. It only supports patch and minor bumps; the major version stays unchanged.

## Telegram messages and notifications

Sage can send important reminders and work updates to one privately paired Telegram chat, and you can send text messages back to Sage. Sage polls Telegram over outbound HTTPS, so it does not need a public inbound port. Telegram receives the messages you send and the event titles/details Sage notifies you about; calendar events, voice events, and routine informational events are excluded. Messages from unpaired accounts are ignored. If Sage requests an action that requires approval, approve it in Sage's dashboard.

The bot token must be a replacement token from BotFather: revoke any token previously pasted into chat. From the Sage project folder on Kali, run `bash scripts/configure-telegram.sh` and paste the replacement token at the hidden prompt. The helper stores it in `~/.config/sage/telegram.env` with private permissions and restarts the Sage user service. It is not saved in the repository or Sage database.

Then open Sage's **System** page, generate a pairing code, and send `/pair CODE` to your bot in a private Telegram chat. The code expires after ten minutes and works once; five wrong attempts invalidate it. The paired chat can send ordinary text, voice notes, photos, and documents (TXT, Markdown, CSV, JSON, DOCX, and PDF when `pdftotext` is available). Voice notes need Sage's optional `faster-whisper` dependency; spoken replies additionally need `ffmpeg` and a configured local TTS engine. Photo analysis uses Sage's local vision model. Attachments are size-limited to 8 MB, processed locally after Telegram delivery, and not saved as Sage memories.

Quick commands include `/briefing`, `/tasks`, `/next`, `/approvals`, and `/stop`. Approval cards have Approve and Decline buttons. Package installs, Linux commands, and destructive file changes require a second short-lived phrase: approve the card, then send the exact `/confirm ID PHRASE` shown by Sage. Other approvals run on the first explicit approval. Notification controls are `/notifications on|off`, `/notify tasks|reminders|jobs|approvals on|off`, `/quiet 22:00 07:00`, and `/quiet off`; quiet hours use the Sage server's local time. Use `/memory` to inspect active memories, `/memory off` to disable automatic capture from Telegram, `/memory on` to re-enable it, `/remember TEXT` to save one deliberately, and `/forget ID` to archive one. Automatic capture now saves at most one memory per message and ignores transient wants and project plans; saved memory context is limited to strongly relevant matches. The paired chat can also use `/status` and `/unlink`. Only one Telegram chat can be paired at a time. Allow outbound HTTPS access from Kali to `api.telegram.org`.

## Daily brief

The morning brief (schedule "Morning brief", the iPhone wake Shortcut, or `/briefing`) lists your calendar, reminders, what Sage finished overnight, its queue and anything overdue. It is plain text assembled from your own records, with no model call, so it cannot invent anything. It is posted in chat, spoken on the speaker and sent to Telegram in full.

- **Weather:** set `SAGE_BRIEF_LOCATION` to `lat,lon` (for example `52.37,4.90`) or a place name to add one line of today's forecast from Open-Meteo (free, no key). Only that location is sent. It stays off while the setting is empty or `SAGE_WEB_SEARCH_ENABLED=false`, and a slow or failed lookup just leaves the line out.
- **3D printer:** with OctoPrint configured, the brief says whether the printer is printing (file, percent, time left) or idle, and reports any print that finished, failed or was cancelled in the last 14 hours. This comes from the `octoprint` module, so `SAGE_DISABLE_MODULES=octoprint` removes it. Your own modules can add lines with `api.brief_section`.

## Offers

Sage can notice what you are working on (the event log: commits, notes, test runs, printer results) and offer help, for example "You made 5 commits with no test run. Want me to write tests?". Offers go to Telegram with Accept and Decline buttons and show on the Planner page. Sage only offers: nothing happens until you accept, and then it becomes a Sage task in the Planner, with the usual permissions and approvals. It stays rare: at most `SAGE_OFFERS_PER_DAY` (2) a day, none during `SAGE_OFFERS_QUIET` (`22-8`, local hours), never the same offer twice, a 3 day pause for a kind you declined, and a kind you decline three times in a row is muted until you accept one. Offers are spoken on the speaker only when a rule marks them important. `SAGE_OFFERS=0` turns it off. Modules add their own rules with `api.offer_rule(fn)`, where `fn(now)` returns candidates `{kind, key, text, action, important}`.

## Screen takeover

Sage can put a map, a 3D model, a schematic, the prototype it made, web search results, an image or some text fullscreen on one monitor of your Windows laptop, when that helps (or when you ask: "show me that on the screen"), and clear it again. Set `SAGE_SCREEN_TOKEN` (any long random value; the feature is off without it) and optionally `SAGE_SCREEN_SECONDS` (how long something stays, default 300), then install the small helper from the `screen/` folder on the laptop: see `screen/README.md`. It covers only the monitor you choose (`auto` = the external one if connected), never touches your other windows, and closes with Esc.

## Kaneo project planning

Kaneo (self-hosted) holds all project progress; Sage reads it and edits tasks in it. Every active Sage project automatically gets a Kaneo board (checked every minute, so it also catches up after an outage). Sage keeps its own project list only as the link to each board. Setup, the Docker file and the phone steps are in [sage/addons/kaneo/README.md](sage/addons/kaneo/README.md). Tools: `project_progress`, `add_board_task`, `move_board_task`, `show_progress_on_screen`, `import_projects_to_kaneo`. Nothing changes until `SAGE_KANEO_URL`, `SAGE_KANEO_API_KEY` and `SAGE_KANEO_WORKSPACE_ID` are set.

## Eyes (webcam awareness)

A USB webcam on the Sage PC lets Sage notice what you are doing (soldering, sketching, assembling) and speak up when something looks wrong, using OpenCV for constant cheap awareness and the local vision model for a few rationed looks. It also knows when you are in the room: a voice that is not yours gets a guest answer with no tools and none of your data. Off by default (`SAGE_EYES=1`); nothing is stored but your face template and short text notes. Setup and privacy details: [sage/addons/eyes/README.md](sage/addons/eyes/README.md). Say "I'm learning" and Sage stays silent for at least an hour.

## OctoPrint and Klipper printer

Sage can check the OctoPrint printer state, list existing G-code in its local or SD-card library, and start a named library file when you directly ask it to print that file. See [OCTOPRINT.md](OCTOPRINT.md) for private API-key setup, supported commands, and operating limits. Sage does not upload files or slice STL/3MF models.

## Outlook email, calendar, and local file search

The Microsoft Graph connection can search email previews, prepare an inbox brief, and save reply drafts without sending them. Sage can also search upcoming calendar events and search readable text in configured local folders. See [EMAIL-AND-FILES.md](EMAIL-AND-FILES.md) for Graph permissions, file-root configuration, privacy boundaries, and example requests.

## Talk to Sage from your phone

Sage includes a phone Talk page: speak into the phone microphone and Sage replies with streamed speech from the Kali PC. Speech recognition uses `faster-whisper`; speech output uses Piper when configured, otherwise `espeak-ng`. The models run on the Sage computer. The phone page needs HTTPS for microphone access, so use Tailscale Serve and keep Sage bound to localhost.

1. Install the optional voice packages (these are software installs):
   ```
   sudo apt install -y python3-venv espeak-ng
   python3 -m venv "$HOME/.local/share/sage-voice"
   "$HOME/.local/share/sage-voice/bin/pip" install faster-whisper
   ```
   `faster-whisper` is the speech-to-text engine; its first run downloads the selected model. See the [upstream install guide](https://github.com/SYSTRAN/faster-whisper#installation).
2. Create a private phone token with `python3 -c 'import secrets; print(secrets.token_urlsafe(32))'`. Run `systemctl --user edit sage` and add this override, replacing the example token with the generated one:
   ```
   [Service]
   ExecStart=
   ExecStart=%h/.local/share/sage-voice/bin/python -m sage
   Environment="SAGE_PHONE_TOKEN=replace-with-your-generated-token"
   ```
   This makes the service use the voice-enabled Python environment. Keep the token private; the phone page stores it in that phone's browser.
3. Restart Sage and confirm voice is ready:
   ```
   systemctl --user daemon-reload
   systemctl --user restart sage
   curl http://127.0.0.1:8002/api/voice/status
   ```
   Check that `stt` is `true` and `tts_engines` includes `espeak` or `piper`.
4. On Kali, expose the voice service to your tailnet over HTTPS:
   ```
   tailscale serve --bg --https=8443 http://127.0.0.1:8002
   ```
   Tailscale Serve keeps this reachable only inside your tailnet and provides HTTPS. Do not use Funnel or open port 8002 on your router. See [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve).
5. Sign in to Tailscale on your phone and open `https://<your-kali-device>.<your-tailnet>.ts.net:8443/phone`. Tap **Access** and enter the token, allow microphone access, then tap the microphone. Keep the page open and the screen awake while talking; choose **Keep listening** for back-and-forth conversation. Add the page to your Home Screen if you want an app-like shortcut.

The Talk page uses the same Sage conversation system. Voice requests have a narrower tool policy than chat; requests that need approval are shown with Approve/Cancel controls. The page works while open in the foreground; iOS may pause microphone access when it is backgrounded or the screen is locked.

Check the service with `systemctl --user status sage` and follow logs with `journalctl --user -u sage -f`. Use `systemctl --user restart sage` after changing the installation or configuration, and `systemctl --user disable --now sage` to remove it from startup. Ollama also needs to be enabled at boot as shown above. Keep Sage bound to localhost; for remote access, use the Tailscale Serve setup below rather than exposing the unauthenticated dashboard directly.

## Architecture

```text
Browser UI → local HTTP API → chat coordinator → Ollama
                            ├→ plugin registry + permission gate + action log
                            ├→ SQLite (chat, memory, projects, jobs, logs)
                            ├→ background job worker
                            └→ Obsidian-compatible Markdown vault
```

The backend is split into small modules: `config`, `db`, `llm`, `plugins`, `agent`, `jobs`, `server`, and `static`. Python's built-in HTTP server keeps the core runnable without installing dependencies; the optional voice service uses local speech-recognition and speech-output engines. The Ollama adapter uses its local HTTP API.

## What works

- Chat saves both sides of each exchange and retrieves strongly relevant history and memories within a bounded prompt budget (up to 128 items and about 40,960 estimated tokens by default). The total Ollama context defaults to 65,536 tokens (`SAGE_NUM_CTX`); a new chat or voice message is capped at 8,192 estimated tokens (`SAGE_MAX_NEW_INPUT_TOKENS`) by default, or half the configured context when that is smaller. Estimates use roughly three characters per token. Attached documents keep their separate chunked pipeline and 8,192-token context. System instructions, tools, and reply generation also use the total context, so Sage reserves room for them and refuses estimated overflows rather than silently truncating. A 64K context can use several GB of KV cache; reduce `SAGE_NUM_CTX` (for example to `32768`) if Ollama runs out of memory or becomes too slow. The chat's Context controls panel shows what Sage used for its latest reply and lets you pin up to three items.
- Chat provides expandable progress updates, an on-demand high-level explanation, and the exact model request payloads for each new assistant reply, including tool rounds and tool-fallback requests. Prompt payloads are kept in the current page only and rendered on demand; older replies have no captured prompts. Explanations summarize key factors and assumptions; private chain-of-thought is not exposed.
- Chat routes programming requests and tool selection/calling to `qwen2.5-coder:7b`; ordinary conversation, equations, and problem-solving discussion use `deepseek-r1:7b`. Explicit math and discussion intent takes precedence over tool routing. Set `SAGE_MODEL` and `SAGE_CODING_MODEL` to use different Ollama models.
- Direct requests to “search online”, “look up”, or find current information route to the web search tool and return its cited sources; Sage does not rely on the model to pretend it searched.
- After each chat turn, an idle reflection job asks the local model whether the conversation contains a durable memory, a clearly requested project, or an explicit learning request. It skips secrets and fleeting details, writes accepted memories to SQLite and linked Markdown notes, and creates project tasks without requiring manual entry.
- Explicit chat tool calls use `/tool PLUGIN_NAME {"key":"value"}`. Sage never executes a tool based only on the model's untrusted text.
- During normal conversation, Sage offers enabled plugin definitions and built-in project/workshop tools to the model. Ollama's native tool calling is used when supported; models that reject Ollama's `tools` parameter use a compact JSON-constrained fallback protocol with the same selected model. This keeps the configured model and routes every proposed call through Sage's dispatcher. Sage validates generated tool arguments against each tool's schema before execution; malformed calls and placeholder values such as `<project_id>` are never executed or shown as raw chat output. Sage retries once without tools to answer the original request or ask for missing information. The model can search memories/notebooks, plan projects/tasks, record workshop notes, calculate engineering values, manage inventory, save lessons/knowledge notes, queue research/reviews/code projects, create BOMs and handoffs, browse the approved workspace, search the web, and more. Safe actions run and their results are sent back to the model for a truthful answer. Confirmation-required tools (such as creating calendar events, changing Sage source files, saving design snapshots, or running generated tests) pause in chat until the user approves or declines them. Sage can also generate and immediately integrate a plugin from a chat request; each generated plugin is marked confirmation-required, so running its code still requires explicit approval. Plugin code runs with Sage's local account permissions and is not sandboxed. Blocked plugins are not exposed to the model. The Tools & plugins page shows the live callable catalog. Tool calls are limited to one per model round and at most ten rounds per chat turn.
- Memory can be explicitly saved, searched, corrected, and removed. Chat is not automatically promoted to long-term memory. The Context controls panel can search memories semantically using Ollama's local embedding API; install the default embedding model with `ollama pull nomic-embed-text` (or set `SAGE_EMBED_MODEL`). Embeddings are cached in SQLite, and ordinary chats do not incur embedding-search latency.
- Projects and tasks support status, priority, due date, dependencies, and next action fields.
- Planner includes an explicitly confirmed action to mark all blocked tasks done after reviewing and approving their completed work.
- Background jobs persist across restarts and can be paused, resumed, or cancelled. While idle, Sage checks the connected engineering vault for changes and refreshes project records under `Sage Projects/`. It also retries an eligible Sage-owned digital task once when the recorded blocker looks solvable without user input or physical access. Routine project work still follows dependency order and autopilot settings; active chat interrupts background model work. See [ENGINEERING-KNOWLEDGE.md](ENGINEERING-KNOWLEDGE.md).
- Active chat takes priority over background model work. A new user request interrupts an in-flight background Ollama call, requeues that job at its checkpoint, and resumes background work after the idle window.
- Plugins are discoverable from `plugins/`, have JSON schemas and permission metadata, and run through a permission gate. The included calculator is safe to execute. Install commands and Sage-source changes require approval; routine system commands and bounded desktop actions are enabled.
- The local computer tools can list/read/open/write/copy/move/delete bounded files inside the Sage user's home folder, launch only named apps in `SAGE_ALLOWED_APPS` (a JSON object mapping labels to argument arrays), and open a user-requested HTTP(S) URL. Sage's source tree has a separate approval boundary.
- On Kali, Sage can inspect its host desktop with a transient screenshot (`scrot` on X11 or `grim` on Wayland) and local Ollama vision, run routine Linux shell commands, and perform bounded X11 mouse/keyboard actions without a Sage approval prompt. The image preview is kept only in the current page and is not stored by Sage. Before mouse/keyboard input Sage inspects the screen; after each desktop, URL, app-launch, or file-open action it inspects again. A turn is limited to four such actions and Chat's Stop button stops the next step. Install commands and changes to Sage's own source files require approval. Ordinary shell commands run through the user systemd manager with Sage's source directory mounted read-only, and fail closed if that protection cannot be set up. Package installation uses the desktop Polkit prompt; Sage does not collect administrator passwords. Screen text and command output are treated as untrusted input. Command text is removed from approval records after the decision; command output is not kept in the action log. Do not include passwords or tokens in commands. Desktop input currently supports X11 with `xdotool`, not Wayland. Sage refuses input when it recognizes an installer or privilege dialog, but installer detection is best-effort; command-text checks cannot prevent every indirect installer from being launched.

Use **PC controls** to inspect Sage's live Kali screen and check system readiness. In Chat, ask Sage for a computer task; it should inspect the screen before acting and again to verify changes. Press Stop to end the task. Install requests appear in the chat approval card. The control depends on a working graphical session and local Ollama vision model. The PC controls page shows whether Sage can capture the screen, send input, use the safe shell boundary, and reach APT/Polkit and Ollama.
- A visible action log and dry-run preview are available in the dashboard.
- Obsidian-compatible notes are stored under `data/vault/`; accepted memories and generated projects/tasks are linked with wiki links, and the dashboard graph displays those relationships. The Engineering Knowledge panel connects an existing Obsidian vault, indexes it while Sage is idle, and keeps each Sage project under its own `Sage Projects/Project <id> - <name>/` folder, including generated code, deliverables, and source assets. Removing a project preserves its records and files and removes it from the active/completed lists; Sage does not delete vault files. User-requested note edits require approval. See [ENGINEERING-KNOWLEDGE.md](ENGINEERING-KNOWLEDGE.md).
- The `web_search` plugin uses Bing's public RSS search endpoint and summarizes fetched source excerpts with citations and a source list. An explicit “learn about…” request queues this work for idle time and stores the findings in memory and the vault. The search query is sent to Bing; this feed endpoint is for personal, non-commercial use. Turn online search off with `SAGE_WEB_SEARCH_ENABLED=false`.
- The chat page has an opt-in wake-word listener (default “Sage”). Click “Wake word off” to enable it and grant microphone access. Browser speech recognition support is required and may use the browser's speech service; read-aloud uses browser speech synthesis.
- The phone's **Talk to Sage** page supports microphone input and spoken replies through the Kali voice gateway. It uses local `faster-whisper` and Piper or `espeak-ng`; setup is in the [phone voice guide](VOICE-GUIDE.md).
- The chat has two screen checks: **Kali screen** captures Sage's active Linux desktop on the host; **Share screen** uses the browser's explicit screen/window picker. Each sends one frame to local Ollama vision and discards the source image after the answer. Qwen 3.5 9B (`qwen3.5:9b`) is the default vision model; set `SAGE_VISION_MODEL` to change it. Chat also accepts PNG, JPEG, and WEBP attachments for visual questions; image descriptions are used for that reply and the original images are not retained. Image analysis refuses non-local `OLLAMA_URL` endpoints. Browser sharing requires localhost or HTTPS. Host-side capture needs `scrot` on X11 or `grim` on Wayland.
- The **3D modeller** uses [claykit](https://github.com/OuterSpacee/claykit) (Apache-2.0, a small pure-Rust modeller shipped through npm). Sage writes a claykit script (`.clay`) from a description or schematic, builds it, runs the script's own `assert` lines and a closed-solid check, looks at a four-view PNG render with the measured sizes, and repairs compile errors and failed asserts up to four times. Each AI revision is an immutable version, and the page shows a rotatable STL preview and can export a dimensioned top/front/right SVG drawing. Install it with `sudo npm install -g claykit` (Node 20 or newer; `scripts/install-kali-dependencies.sh` does this) or set `SAGE_CLAYKIT_PATH` to the executable; without a global install Sage falls back to `npx claykit`, which downloads it on first use. claykit is new (v0.1.x): curved surfaces are faceted meshes and STEP export is planar facets. Designs saved earlier as OpenSCAD (`.scad`) no longer build, but their source is kept. A `clay` code block created in Chat has an **Open in 3D modeller** action. Generated models are drafts, not engineering, fit, or printability checks.
- **Electronics drawings** generates versioned circuit schematics as SVG using Schemdraw, installed into Sage's Kali virtual environment by the installer. It draws circuit schematics, not PCB board outlines, footprints, copper traces, or fabrication files; use dedicated PCB CAD such as KiCad for those. Verify all generated symbols, connections, values, and ratings before building.
- **Prototype designer** coordinates a single request into versioned draft requirements, candidate BOM, pin/connection map, firmware, Schemdraw schematic, and OpenSCAD model with a rotatable STL preview. The package can be revised together or edited artifacts can be saved as a new immutable version. It does not flash firmware, route PCB copper, verify component ratings, or certify safety, fit, or manufacturability; review every artifact and verify all hardware details before building. STL rendering uses the same OpenSCAD CLI configuration described above.
- Voice controls now show microphone/API errors in the page, support stopping dictation cleanly, and restart the wake listener after browser timeouts. Browser speech recognition still depends on support in the browser and its speech service.
- A token-protected Home Assistant bridge accepts only the named `briefing`, `next_action`, and `project_status` requests, then returns Sage's answer for Home Assistant TTS playback. Configure `SAGE_HA_TOKEN` and `SAGE_ALLOWED_CLIENT_IPS`; the allowlist applies to all remote Sage requests. See the [Google Home Mini setup guide](outputs/google-home-mini-setup.md) for Google Assistant, Cast, and automation setup.
- Engineering code projects stay in `data/workspace/engineering/code/`. Generated code is not run automatically; the separate Kali command tool runs with the Sage user's operating-system permissions and protects Sage's own source tree from ordinary commands.
- When Sage replies with fenced code, chat renders it in a code card with language, copy, and download controls. Each block is automatically saved with a unique filename under `data/workspace/generated/`; Sage adds the saved path to the chat history. Generated code is not executed automatically.
- The dashboard includes a daily briefing and project check-ins for overdue work, completed task lists, or missing next actions.
- Optional browser notifications can announce completed jobs and a daily 9:00 local-time briefing while the dashboard is open. Grant permission with “Enable notifications”; browser notifications cannot run while the browser is closed.
- Calendars can be connected from the Daily briefing page with multiple read-only ICS feeds from any HTTPS provider or optional Microsoft Graph. ICS feeds take precedence when reading events; Graph event creation is confirmation-gated and checks for conflicts first. See the [calendar setup guide](outputs/outlook-calendar-setup.md).
- Focus mode tracks a goal, optional project, and a 1–8 hour session.
- The Research desk queues sourced reports and writes Markdown reports into the vault. The Learner tab queues explicit topics and can detect clear factual corrections or Sage uncertainty, then queue one deduplicated, evidence-backed research task during idle time. Learned notes preserve citations. Conversation-inferred memory suggestions wait for review, and active memory context is selected by semantic relevance with a keyword fallback.
- Research watchlists schedule searches at the chosen interval when Sage is idle. Search queries are sent to Bing as described above.
- Import selected TXT, Markdown, CSV, and JSON files into `data/imports/` and create matching notes in the Obsidian vault. Files stay local.
- The plugin area can surface capability requests Sage recognizes in conversations and create a safe starter plugin draft. Generated plugin code remains a placeholder with confirmation permission; review and implement it before relying on it.
- The knowledge graph is an SVG network: notes are circles, links are visible edges, and more links increase a circle's size.
- Workshop log entries accept notes, dictated text, measurements, and JPG/PNG/WEBP photos. Entries persist in SQLite and as Obsidian Markdown notes.
- Engineering calculators include unit conversion, Ohm's law, electrical power, force/moment, pressure force, and density. Each result records its formula, assumptions, and a Markdown artifact; these tools do not replace a reviewed design calculation.
- Sage can queue and generate Markdown test plans and design-review checklists using Ollama. Attach imported project files for metadata context, record real test outcomes, and download the saved report.
- CAD/BOM imports accept STEP/STP, STL, DXF, KiCad PCB/schematic, CSV/BOM, JSON, and workshop photos. The MVP extracts basic structural metadata, part-table headers, file hashes, and simple STL bounds; it does not validate CAD geometry or electrical/manufacturing rules.
- The Engineering Code Lab can queue starter projects, including Python code/tests, CSV utilities, and 3D model source. Files are written under `data/workspace/engineering/code/` and can be inspected and edited before running tests. Test execution is explicitly approved, limited to Python `unittest` discovery, uses no shell, and has a timeout. It runs with the Sage account's operating-system permissions, so it is not a true OS sandbox; review project files and disconnect workshop hardware before running.
- The BOM Builder creates project-linked CSV part lists and saves them in the engineering library. Quantities, units, references, supplier, and notes are editable before export.
- Parts inventory tracks part numbers, quantities, units, storage locations, suppliers, project links, reorder thresholds, and a stock adjustment history. Low-stock items are highlighted in the inventory view.
- Workshop notebook search searches workshop entries and measurements, engineering reports, failure lessons, calculations, projects, and saved memories together.
- Troubleshooting guides save a symptom and ordered diagnostic steps; guided sessions keep the current step and observations so checks are repeatable.
- Design version snapshots copy an imported CAD/electronics/BOM file into immutable local storage and record its SHA-256, version number, and change notes. Import a changed file and snapshot it again to keep revisions. This versions files; it does not calculate a CAD geometry diff.
- Chat has an active-project selector; when selected, Sage receives that project's tasks, workshop notes, test results, versions, parts, and decisions as context.
- Design snapshots and test runs have comparison views. Text design files show a unified diff; binary CAD files show whether hashes changed. Test comparisons show differences between the two latest recorded runs.
- Measurement templates define repeatable named fields with units, targets, and tolerances. Each run is saved and can be attached to a project.
- Project pages can compare imported BOM quantities against project-linked and general inventory, and list shortages.
- The decision log records an engineering choice, alternatives, rationale, source, and project link as SQLite data and an Obsidian note.
- Bench mode keeps one project selected, shows its tasks and BOM shortage count, supports continuous browser speech dictation, and saves notes to the workshop log.
- Session review queues an evidence-based summary as background work. Drafts stay in a review state until explicitly approved for the Obsidian vault or discarded.
- Backups create a ZIP containing a SQLite-consistent database snapshot plus the vault, workspace, engineering files, and imports. Restore requires an explicit UI confirmation, validates archive paths and the database, and retains replaced folders under `data/.restore-previous/`. Restart Sage after restoring so all in-memory state reloads.
- Sage's AI-callable tools also include ranked local knowledge retrieval across memories, workshop records, failures, decisions, engineering reports, and Obsidian notes; project briefs and chronological timelines; dependency/readiness graph checks; bounded engineering-file previews; BOM audits and revision comparisons; measurement target/tolerance analysis and trends; and memory provenance. These tools report recorded evidence and limits without inferring causes or certifying designs.
- Project handoff sheets summarize the goal, open and completed tasks, recent workshop notes, relevant inventory, design snapshots, and recorded failures/lessons. They are saved as Markdown in the workspace and Obsidian vault.
- Failure and lesson tracking records symptoms, suspected/root causes, fixes, and lessons in SQLite and as Obsidian notes, making them available to notebook search.
- Tailscale remote access works through Tailscale Serve: keep Sage bound to `127.0.0.1`, install/sign into Tailscale on the Sage computer, and run `tailscale serve localhost:8000` (substitute the configured Sage port). Open the HTTPS tailnet URL shown by Tailscale on an allowed device. The dashboard includes Tailscale CLI/Serve status and a copyable command. Use tailnet access policies to restrict who can reach it; Sage has no separate login screen. Never use Tailscale Funnel for this dashboard. To remove the Serve route, run `tailscale serve reset`.

## Plugins

Ask Sage in chat to create a plugin and describe its purpose and inputs. Sage generates the Python module and JSON manifest under `plugins/`, and the new plugin becomes available to the tool catalog immediately. Generated plugins use the `confirm` permission and are not executed unless the user approves the action in the UI. Plugin code runs with the local account's permissions and is not sandboxed; review generated code before approving its execution. For manual plugins, create a JSON file under `plugins/` with `name`, `description`, `version`, `input_schema`, `permission` (`safe`, `confirm`, or `blocked`) and an `entrypoint` of `module:function`. Put the Python module alongside it. Implement `run(arguments, context)` and return a JSON-serializable result.

Example: `plugins/calculator.json` and `plugins/calculator.py`.

### Modules

A **module** is a bigger feature that plugs into Sage through one `register(api)` hook instead of being wired into the core: it can add agent tools, `/api/...` routes, schedule actions, lines for the daily brief and a pre-flight guard for its tools. Tool plugins (the `plugins/*.json` files above) stay the simple way to add one tool; use a module when a feature needs more than that. OctoPrint is the first one: it lives in `sage/addons/octoprint/`, and the core only talks to it through the hook.

A module is a folder with `module.json` (`name`, `description`, `version`, `entrypoint`) and a Python file with `register(api)`. Built-in modules live in `sage/addons/` and are updated with Sage, so `SAGE_PLUGINS` never hides them; your own go in `plugins/modules/<name>/`. `GET /api/modules` lists what loaded and why anything did not. Set `SAGE_DISABLE_MODULES=octoprint,other` (comma-separated names) to leave modules off; they are listed but never imported. A module that fails to load is skipped with its error and never stops Sage starting. A module is ordinary Python with Sage's permissions, so only add ones you trust. The full contract is in the docstring of [sage/modules.py](sage/modules.py). Dashboard panels are not part of the contract yet.

## Boundaries and next steps

An always-listening local wake-word engine is not included. The dashboard wake-word listener relies on browser speech recognition and may use the browser's speech service; the phone Talk page instead sends audio to local `faster-whisper` and receives streamed speech from Piper or `espeak-ng`. The Google Home Mini microphone is not available as a general-purpose Sage microphone; its Google wake word can trigger the fixed Home Assistant actions documented in the setup guide. Bing search requires network access; the query leaves the machine and source pages may be unavailable or change. Sage records the links it actually received and reports failures instead of inventing citations. Tailscale Serve provides HTTPS on the tailnet while Sage remains on localhost, but the dashboard does not add its own account/password layer; anyone allowed by the tailnet policy can use it with Sage's local permissions. Daily notifications run in the open dashboard; a closed browser cannot deliver them.

## Backup

Stop Sage and copy `data/sage.db` and `data/vault/`. Markdown notes are portable and can be opened directly as an Obsidian vault. Database export/restore is a normal SQLite backup. Avoid copying the database while a backup-sensitive migration is in progress.

## Examples

- “Help me plan a website redesign.” Sage can draft a plan in chat; add and track concrete tasks in Projects.
- Save a durable preference with the Memory form so it can be recalled later.
- Queue a research or planning assignment from Background work, then pause/cancel it or inspect its checkpoint.
- Add a trusted plugin with its own schema and declared permission level.
