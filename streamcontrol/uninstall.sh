#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
[[ $EUID != 0 && $# == 0 ]] || { echo 'Run as normal user without arguments.'; exit 1; }
data=${XDG_DATA_HOME:-$HOME/.local/share}
config=${XDG_CONFIG_HOME:-$HOME/.config}
app="$data/streamcontrol"
for file in streamcontrol.py game_icons.py window_state.py version.py chevron-dark.svg chevron-light.svg streamcontrol.svg; do rm -f -- "$app/$file"; done
rm -f -- "$data/applications/streamcontrol.desktop" "$config/autostart/streamcontrol.desktop"
echo 'Application launchers and installed source removed. User settings retained. Quit any running instance manually.'
