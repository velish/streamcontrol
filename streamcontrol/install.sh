#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python -c 'import PySide6' || { echo 'Install pyside6 first: sudo pacman -Syu --needed pyside6'; exit 1; }
command -v pactl >/dev/null
mkdir -p ~/.local/share/streamcontrol ~/.local/share/applications ~/.config/autostart
install -m 755 streamcontrol.py ~/.local/share/streamcontrol/streamcontrol.py
install -m 644 game_icons.py window_state.py ~/.local/share/streamcontrol/
install -m 644 chevron-dark.svg chevron-light.svg ~/.local/share/streamcontrol/
cat > ~/.local/share/applications/streamcontrol.desktop <<EOF
[Desktop Entry]
Type=Application
Name=StreamControl
Exec=/usr/bin/python "$HOME/.local/share/streamcontrol/streamcontrol.py"
Icon=audio-volume-high
Categories=AudioVideo;Audio;Qt;
Terminal=false
EOF
cp ~/.local/share/applications/streamcontrol.desktop ~/.config/autostart/streamcontrol.desktop
echo 'Installed. Launch StreamControl from KDE application menu.'
