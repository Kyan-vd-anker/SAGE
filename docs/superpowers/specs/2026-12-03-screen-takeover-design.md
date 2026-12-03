# Sage shows things on your screen: design

## Intent
Sage sometimes has something worth looking at (a map, a 3D model, an image, a short text). Today it can only say it or put it in the chat. The user wants Sage to put it on a chosen monitor of their Windows laptop by itself, ideally only on the external HDMI monitor, and then hand the screen back untouched.

## Goals
- Sage can show a map, a rendered OpenSCAD 3D model, an image or a short text on the user's laptop, fullscreen, on one chosen monitor.
- It covers only that monitor; other windows and the other monitor are untouched, and nothing is rearranged afterwards.
- It goes away when the user presses Esc or clicks Close, when Sage says it is done, or after a timeout (default 5 minutes).
- Works with the laptop's own screen when no external monitor is connected.

## Approved scope (user, 2026-12-03)
Sage shows things on its own judgment when they are useful, and when the user asks: search results, a sketch (a schematic or other drawing), a map, a 3D model, or the prototype it created. So the content kinds are: `map`, `model`, `schematic` (an existing schematic version's SVG), `prototype` (an existing prototype version: summary, schematic, 3D model, components), `search` (web search results as a readable page with source links), `image` and `text`. "Useful" means Sage may call the tool after finishing something the user is waiting for (a search, a prototype, a model); it still never interrupts on a timer.

## Non-goals
- No server HDMI output or monitor input switching (DDC/CI). It may be added later; the pages built here would be reused.
- No phone involvement, no remote control of the laptop, no screen capture.
- No interrupting by itself without a reason: Sage shows things as part of an answer or a task the user started, not on a timer. (A later proactive-offer rule can reuse the same tool.)

## Anti-goals
Failing would be: a window that cannot be closed, a window that lands on the wrong monitor and hides work, or any other device on the network being able to put content on the laptop.

## Approaches considered
- **A. Small helper on the laptop (chosen):** the helper asks Sage for work and opens a fullscreen browser window on the chosen monitor. Laptop makes outgoing requests only.
- B. Server HDMI plus monitor input switching: needs a video output on the server and DDC/CI support, and Windows may rearrange windows when the input leaves. Rejected for now.
- C. A dashboard tab only: cannot choose a monitor or take the screen. Rejected.

## Design (my calls, marked as such)
- **Sage side:** a built-in module `sage/addons/screen/` using the existing module contract (`api.tool`, `api.route`).
  - Tool `show_on_screen(kind, ...)` with kind `map` (place name or `lat,lon`), `model` (an OpenSCAD design/version id), `image` (a file in the workspace or vault) or `text` (markdown, short). Tool `close_screen()`. One item at a time; a new item replaces the old.
  - Routes: `GET /api/screen/poll` (helper long-poll, returns the current item or nothing), `POST /api/screen/dismiss`, and `GET /screen/view?id=...` which serves the self-contained page for the item (map, model viewer, image, text) with a Close button and Esc handler that call dismiss.
  - Map: Leaflet with OpenStreetMap tiles in the page, place name geocoded by Sage once (Nominatim, one request, cached). Needs internet on the laptop. (My call.)
  - Model: reuse the existing OpenSCAD mesh endpoint and the viewer code already in `openscad.js`, wrapped in a fullscreen page. (My call.)
- **Laptop helper:** `screen/sage_screen.py`, Python standard library plus ctypes, Windows only, with an `install.ps1` that makes it start at login (a shortcut in the Startup folder).
  - Config file next to it: `server` URL, `token`, `monitor` (number, name, or `auto`). `auto` = first non-primary monitor if present, otherwise the primary.
  - Reads monitor rectangles with `EnumDisplayMonitors`, opens Edge (fallback Chrome) as `--app=<url> --window-position=x,y --window-size=w,h --kiosk`-style fullscreen on that rectangle with a throwaway profile folder so it never touches the user's browser.
  - Closes the window (kills only the process it started) when dismissed, replaced or timed out.
- **Security:** the helper and its page requests carry a shared token (`SAGE_SCREEN_TOKEN`; the module is off when unset). Content pages only render server-built content, never arbitrary URLs, so Sage cannot be made to open a web page of someone else's choosing. Poll and dismiss reject a wrong token.
- **Voice:** "show me on the screen" / "put it on the monitor" works through the same tool; Sage still speaks a short line.

## Left to the builder
Exact page styling (match the dashboard theme), how the helper reports monitor errors (print to a log file), packaging text in the README, tests for the module (tool validation, token check, one item at a time, dismiss and timeout) and for monitor choice logic with fake monitor lists.
