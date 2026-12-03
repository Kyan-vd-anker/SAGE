# Sage screen helper (Windows laptop)

Lets Sage put a map, 3D model, schematic, prototype, search results, image or text fullscreen on one monitor of this laptop, and take it away again. Only that monitor is covered; your other windows are untouched.

1. On the Sage server set `SAGE_SCREEN_TOKEN` to a long random value (for example in the systemd override), add the laptop's IP address to `SAGE_ALLOWED_CLIENT_IPS` (otherwise Sage answers 403 and the helper only logs it), and restart Sage.
2. Copy this `screen` folder to the laptop. Python 3 and Edge or Chrome must be installed.
3. In PowerShell, in this folder: `.\install.ps1` (first run creates `sage-screen.conf`), fill in `server` and `token`, then run `.\install.ps1` again.
4. `monitor` in the conf: `auto` (the external monitor if there is one, otherwise the laptop screen), a number (`2` = second monitor), or part of the monitor name.

Close it with Esc or the Close button, or tell Sage to clear the screen. It also clears itself after `SAGE_SCREEN_SECONDS` (default 300). Problems are written to `sage-screen.log`.
