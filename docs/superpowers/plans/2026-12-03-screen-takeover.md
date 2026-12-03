# Screen Takeover Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Sage can put a map, 3D model, schematic, prototype, search results, image or text fullscreen on one chosen monitor of the user's Windows laptop, and take it away again.

**Architecture:** A built-in module `sage/addons/screen/` holds one "current item" in memory and exposes two tools plus token-checked `/api/screen/*` routes. A static page `sage/static/screen.html` renders the item. A Windows helper `screen/sage_screen.py` long-polls Sage and opens/closes a fullscreen Edge window on the chosen monitor.

**Tech Stack:** Python stdlib server (module contract in `sage/modules.py`), vanilla JS + canvas, Leaflet from a CDN for maps, ctypes `EnumDisplayMonitors` on the laptop. Tests: `python -m unittest`.

**Spec:** `docs/superpowers/specs/2026-12-03-screen-takeover-design.md`

## Global Constraints

- Module is off unless `SAGE_SCREEN_TOKEN` is set (`config.SCREEN_TOKEN`); every `/api/screen/*` route and tool refuses without it or with a wrong token (`hmac.compare_digest`).
- Sage only ever shows content it built; no tool argument is a URL that gets opened.
- One item at a time; showing a new item replaces the old; default timeout 300 s (`SAGE_SCREEN_SECONDS`).
- Use `main` only; do not commit unless the user asks. Windows file quirks: edit CRLF files with the Edit tool, never bash heredocs with backslashes.
- Item JSON must stay under 6 MB.

## Review Focus

- A wrong or missing token on poll, item and dismiss returns 401 and leaks nothing.
- Showing a second item while the first is open replaces it; the helper never ends up with two windows.
- Dismiss by the page after Sage already replaced the item must not close the new item (dismiss carries `seq`).
- No external monitor connected: `auto` picks the primary monitor, never crashes.
- A 3D model with a huge or unreadable mesh degrades to a text message instead of an error page.

---

### Task 1: Screen state, tools and token (module core)

**Files:**
- Create: `sage/addons/screen/module.json`, `sage/addons/screen/module.py`
- Modify: `sage/config.py` (add `SCREEN_TOKEN`, `SCREEN_SECONDS`)
- Test: `tests/test_screen.py`

**Interfaces:**
- Produces in `module.py`: `show(item: dict) -> int` (stores item, returns new `seq`, wakes pollers), `close() -> int`, `poll(since: int, wait: float) -> dict` returning `{'seq': int, 'item': dict|None}` (item `None` means closed; returns immediately when `seq != since`, else waits up to `wait`), `dismiss(seq: int) -> bool` (only closes when `seq` is current), `token_ok(value: str) -> bool`, and `register(api)`.
- Config: `SCREEN_TOKEN = os.getenv("SAGE_SCREEN_TOKEN", "")`, `SCREEN_SECONDS = int(os.getenv("SAGE_SCREEN_SECONDS", "300"))`.
- Item shape: `{'kind': str, 'title': str, 'data': dict, 'expires': float}`; the item expires itself (`poll` reports `item: None` once `time.time() > expires`).

- [ ] **Step 1: Write failing tests** in `tests/test_screen.py` (class `StateTests`): `show` increments seq and `poll(0, 0)` returns the item; `close` makes the next poll `item None` with a higher seq; `dismiss(old_seq)` after a newer `show` returns False and leaves the item; an item past `expires` polls as `None`; `poll(seq, 0.2)` with no change returns after ~0.2 s with the same seq; `token_ok('')` is False when `config.SCREEN_TOKEN` is empty and for a wrong value, True for the right one.
- [ ] **Step 2:** Run `python -m unittest tests.test_screen` — expect ImportError/FAIL.
- [ ] **Step 3: Implement** `module.py` state with a `threading.Condition`, `module.json` (`name: screen`, `entrypoint: module.py`, same shape as `sage/addons/octoprint/module.json`) and the two config lines. `register(api)` is added in Task 3; for now register nothing.
- [ ] **Step 4:** Run tests — expect PASS.

### Task 2: Content builders

**Files:**
- Modify: `sage/addons/screen/module.py`
- Test: `tests/test_screen.py` (class `BuilderTests`)

**Interfaces:**
- Consumes: `openscad.mesh_path(version_id) -> Path|None`, `openscad._design(id)` (has `versions[0]['id']`), `schematic._design(id)` / `schematic._version(id)` (has `svg`), `prototype._design(id)` / `prototype._version(id)` and `prototype.mesh_path`.
- Produces: `build_item(kind: str, args: dict) -> dict` returning the item shape from Task 1 (without `expires`; `show` adds it) and raising `ValueError` with a plain message for bad input. Kinds and `data`:
  - `map`: args `place` (text) or `lat`,`lon`; `data = {'lat': float, 'lon': float, 'label': str, 'zoom': int}`; a place is geocoded once via Nominatim (`https://nominatim.openstreetmap.org/search?format=json&limit=1&q=`, header `User-Agent: Sage`), cached in a module dict.
  - `model`: args `design_id` (int) and optional `version_id`; `data = {'triangles': [floats], 'title': str}` from `mesh_triangles(path, limit=20000) -> list[float]` (parses binary or ASCII STL, decimates to at most `limit` triangles, returns flat x,y,z list normalised to the unit box); unreadable mesh raises `ValueError('The 3D model has no readable mesh.')`.
  - `schematic`: args `design_id`, optional `version_id`; `data = {'svg': str}`.
  - `prototype`: args `design_id`, optional `version_id`; `data = {'summary': str, 'components': [{'ref','name','role'}], 'svg': str, 'triangles': [floats]}` (each part optional if missing).
  - `search`: args `title`, `items` list of `{title, url, snippet}` (max 12, strings trimmed to 300 chars, url must start `http://` or `https://`); `data = {'items': [...]}`.
  - `image`: args `path` inside `config.WORKSPACE` or `config.VAULT` (resolve and `relative_to`), png/jpg/gif/webp, max 4 MB; `data = {'src': 'data:...;base64,...'}`.
  - `text`: args `title`, `text` (max 4000 chars); `data = {'text': str}`.

- [ ] **Step 1: Write failing tests**: `mesh_triangles` on a tiny ASCII STL and a tiny binary STL (built with `struct`) returns 9 floats per triangle within 0..1; a decimation test (30,000 triangles → ≤ 20,000); `build_item('search', ...)` rejects a `javascript:` url and caps items at 12; `build_item('image', {'path': '../etc/passwd'})` raises; `build_item('map', {'lat': 52.37, 'lon': 4.89})` works without network; place geocoding is called once for a repeated place (patch the fetch function `_geocode`); `build_item('text', ...)` over 4000 chars raises; `build_item('nonsense', {})` raises.
- [ ] **Step 2:** Run — expect FAIL.
- [ ] **Step 3: Implement** the builders; keep each kind a small function in a `_BUILDERS` dict. Item total size over 6 MB raises `ValueError('That is too large to show.')`.
- [ ] **Step 4:** Run — expect PASS.

### Task 3: Tools and routes, login bypass

**Files:**
- Modify: `sage/addons/screen/module.py` (`register`), `sage/server.py` (`login_required`, around line 100)
- Test: `tests/test_screen.py` (class `RouteTests`)

**Interfaces:**
- Consumes: Task 1 and 2 functions; `api.tool(name, description, schema, handler, keywords=(), permission='safe')`, `api.route(method, path, handler)` where GET handlers receive `q(key, default='')` and POST handlers receive the body dict.
- Produces: tools `show_on_screen` (schema: `kind` enum map/model/schematic/prototype/search/image/text plus the args from Task 2; returns a short confirmation string) and `close_screen`; the tool description says: use it when something is genuinely useful to see (results the user is waiting for, a sketch, a map, the prototype just created) or when asked; never for chit-chat. Keywords: `show me`, `on the screen`, `on the monitor`, `put it on`, `show on screen`, `display it`. Routes: `GET /api/screen/poll?token&since&wait` → `{'seq', 'item'}` (wait capped at 25), `GET /api/screen/item?token` → current `{'seq','item'}` immediately, `POST /api/screen/dismiss` body `{token, seq}` → `{'closed': bool}`. A wrong token raises `PermissionError`; **check how `sage/server.py` maps exceptions from module routes and make `PermissionError` return HTTP 401** (add that mapping only if absent).
- `sage/server.py`: `login_required` returns `False` for paths starting `/api/screen/` and for `/static/screen.html`, `/static/screen.js`, `/static/screen.css` (the routes check the token themselves; the static files contain no data).

- [ ] **Step 1: Write failing tests**: tool `show_on_screen` with the module disabled (no token) returns an error string and shows nothing; with a token set, the tool call stores an item (`poll(0,0)['item']['kind']`); `close_screen` closes; routes reject a wrong token with `PermissionError`; `dismiss` with a stale seq returns `{'closed': False}`; `login_required` is False for `/api/screen/poll` and `/static/screen.html` and still True for `/api/plan` when `config.PASSWORD` is set (use a stub handler object, patching `config.PASSWORD`).
- [ ] **Step 2:** Run — expect FAIL.
- [ ] **Step 3: Implement** registration and the `server.py` exemption.
- [ ] **Step 4:** Run `python -m unittest tests.test_screen tests.test_modules` — expect PASS (the `tests/test_modules.py` file may be named differently; run the modules test file that exists).

### Task 4: The screen page

**Files:**
- Create: `sage/static/screen.html`, `sage/static/screen.js`, `sage/static/screen.css`
- Test: `tests/test_static_syntax.py` already runs `node --check` on every dashboard script; extend nothing, just run it.

**Interfaces:**
- Page URL: `/static/screen.html#token=<token>`. `screen.js` reads the token from `location.hash`, polls `/api/screen/poll?token=&since=&wait=25` in a loop, renders by `item.kind`, and closes via a Close button and Esc by `POST /api/screen/dismiss {token, seq}` then `window.close()` (the helper also kills the process when polling reports `item: null`).
- Renderers: `map` (Leaflet loaded from `https://unpkg.com/leaflet@1.9.4/dist/leaflet.js` and its css, OSM tiles, a marker and the label), `model` and the model part of `prototype` (canvas, auto-rotating flat-shaded triangles with simple painter's-algorithm sorting and drag to rotate), `schematic`/svg (the SVG string inserted as an `<img>` via `data:image/svg+xml;utf8,` to avoid script injection), `search` (list of title links as plain text with the url shown, no clickable navigation needed), `image`, `text` (rendered with `textContent` inside `<pre>`-like wrapping). Never use `innerHTML` with item data.
- Style: dark, large type, match dashboard colours from `sage/static/style.css` variables where easy; a small Close button top right and the title top left; no scrollbars on map/model.

- [ ] **Step 1:** Write the three files.
- [ ] **Step 2:** Run `python -m unittest tests.test_static_syntax` — expect PASS.
- [ ] **Step 3:** Manual check (state in the report that it was done or not): start Sage with `SAGE_SCREEN_TOKEN=test`, open `/static/screen.html#token=test` in the built-in browser, show a `text` and a `model` item through the tool or a quick script, and confirm they render and Esc closes.

### Task 5: Windows helper

**Files:**
- Create: `screen/sage_screen.py`, `screen/sage-screen.conf.example`, `screen/install.ps1`, `screen/README.md`
- Test: `tests/test_screen_helper.py`

**Interfaces:**
- Produces in `sage_screen.py`: `pick_monitor(monitors: list[dict], setting: str) -> dict` where a monitor is `{'x','y','w','h','primary': bool, 'name': str}`; `setting` is `auto` (first non-primary, else primary), a 1-based number, or a name substring; unknown setting falls back to `auto`; an empty list raises `RuntimeError`. `browser_command(url: str, monitor: dict, profile_dir: str) -> list[str]` building the Edge (fallback Chrome) command with `--app=<url>`, `--user-data-dir=<profile_dir>`, `--window-position=x,y`, `--window-size=w,h`, `--kiosk`, `--no-first-run`, `--disable-extensions`. `list_monitors() -> list[dict]` via ctypes `EnumDisplayMonitors`/`GetMonitorInfoW` (Windows only, imported lazily). `main()` loop: read `sage-screen.conf` (JSON: `server`, `token`, `monitor`), poll `/api/screen/poll`, start the window when an item arrives, terminate only its own process when the item is `None`, replaced (new seq: restart) or the process exits on its own (then POST dismiss), sleep 5 s and retry on network errors, log to `sage-screen.log` next to the script.
- `install.ps1`: copies a shortcut to `shell:startup` that runs `pythonw sage_screen.py`; prints how to fill the conf.

- [ ] **Step 1: Write failing tests**: `pick_monitor` with two monitors and `auto` returns the non-primary; with one returns it; with `2` returns the second; with a name substring matches; empty list raises; `browser_command` contains `--app=` with the url and the exact `--window-position=1920,0` and `--window-size=1920,1080` for a monitor at x=1920.
- [ ] **Step 2:** Run — expect FAIL.
- [ ] **Step 3: Implement** the helper. Standard library only. The page URL is `<server>/static/screen.html#token=<token>`.
- [ ] **Step 4:** Run `python -m unittest tests.test_screen_helper` — expect PASS.

### Task 6: Docs and wrap-up

**Files:**
- Modify: `README.md` (new "Screen takeover" section: set `SAGE_SCREEN_TOKEN` on Kali, copy `screen/` to the laptop, fill conf, run `install.ps1`, what Sage can show), `CHANGELOG.md` (Unreleased entry), `docs/superpowers/specs/2026-12-03-screen-takeover-design.md` only if the build differs from it.
- Test: full suite.

- [ ] **Step 1:** Write the docs.
- [ ] **Step 2:** Run `python -m unittest discover -s tests` and compare with the known baseline (about 15 failures and 29 errors before this work, plus `test_changelog_head_matches_version`); new tests must all pass and no new failures may appear.

