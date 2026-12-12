#!/bin/sh
# Point Sage at this stack's OctoPrint and print queue. Run once on the Kali PC; the key is never shown.
set -e
key=$(sed -n 's/^OCTOPRINT_API_KEY=//p' "$(dirname "$0")/.env")
[ -n "$key" ] || { echo "No OCTOPRINT_API_KEY in .env yet (see the README)."; exit 1; }
f=$HOME/.config/sage/octoprint.env
cp -p "$f" "$f.bak"
sed -i -e '/^SAGE_OCTOPRINT_URL=/d' -e '/^SAGE_OCTOPRINT_API_KEY=/d' -e '/^SAGE_PRINTQUEUE_URL=/d' -e '$a\' "$f"
printf 'SAGE_OCTOPRINT_URL=http://127.0.0.1:5080\nSAGE_OCTOPRINT_API_KEY=%s\nSAGE_PRINTQUEUE_URL=http://127.0.0.1:5081\n' "$key" >> "$f"
systemctl --user restart sage
echo "Sage now uses the OctoPrint and print queue on this PC."
