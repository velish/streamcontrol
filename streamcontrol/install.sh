#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID != 0 ]] || { echo 'Run as your normal user.'; exit 1; }
[[ $# == 0 || ( $# == 1 && $1 == --autostart ) ]] || { echo 'Usage: install.sh [--autostart]'; exit 1; }
python -c 'import PySide6' || { echo 'PySide6 required'; exit 1; }
for cmd in pactl parec; do command -v "$cmd" >/dev/null || { echo "Missing $cmd"; exit 1; }; done
python -c 'import dbus' 2>/dev/null || echo 'Warning: python-dbus required for KDE Wayland live meters.'
data=${XDG_DATA_HOME:-$HOME/.local/share}
config=${XDG_CONFIG_HOME:-$HOME/.config}
app="$data/streamcontrol"
mkdir -p "$app" "$data/applications"
install -m 755 streamcontrol.py "$app/"
install -m 644 game_icons.py window_state.py version.py chevron-dark.svg chevron-light.svg streamcontrol.svg "$app/"
python - "$app" "$data/applications/streamcontrol.desktop" <<'PY'
import sys
from pathlib import Path
# Desktop Entry Exec quoting, including literal percent field codes.
def quote(s):
    return '"'+s.replace('\\','\\\\\\\\').replace('"','\\\\"').replace('$','\\\\$').replace('`','\\\\`').replace('%','%%')+'"'
Path(sys.argv[2]).write_text('[Desktop Entry]\nType=Application\nName=StreamControl\nExec='+quote(sys.executable)+' '+quote(str(Path(sys.argv[1])/'streamcontrol.py'))+'\nIcon='+str(Path(sys.argv[1])/'streamcontrol.svg')+'\nCategories=AudioVideo;Audio;Qt;\nTerminal=false\n')
PY
if [[ ${1:-} == --autostart ]]; then
    mkdir -p "$config/autostart"
    cp "$data/applications/streamcontrol.desktop" "$config/autostart/streamcontrol.desktop"
elif [[ -f "$config/autostart/streamcontrol.desktop" ]]; then
    echo 'Existing autostart retained; use --autostart to update it.'
fi
echo 'Installed. Quit any running old instance before launching.'
