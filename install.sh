#!/usr/bin/env bash
# One-line installer for Kali, Debian and Ubuntu (systemd): installs Sage into ~/SAGE and starts it at boot.
#   curl -fsSL https://raw.githubusercontent.com/Kyan-vd-anker/SAGE/main/install.sh | bash
set -euo pipefail
TARGET="${SAGE_DIR:-$HOME/SAGE}"
command -v git >/dev/null 2>&1 || { sudo apt-get update && sudo apt-get install -y git; }
if [[ -d "$TARGET/.git" ]]; then
  git -C "$TARGET" pull --ff-only
else
  git clone https://github.com/Kyan-vd-anker/SAGE.git "$TARGET"
fi
exec bash "$TARGET/scripts/install-kali.sh"
