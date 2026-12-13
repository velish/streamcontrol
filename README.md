# StreamControl

Persistent per-application audio control for Linux with PipeWire, WirePlumber and PySide6. Free community software by velish, licensed GPL-3.0-or-later. Optional donations are planned; no paid features.

## Distribution candidate 0.6.0

Initial target: Arch/Garuda, KDE Plasma Wayland. Other environments are not yet validated. Native package installation does not enable autostart or modify personal settings. Quit existing instances before upgrading. Remove any older per-user installation using its own uninstall script before installing the native package: a local desktop entry can shadow the system entry. Back up your configuration first. Do not use the manual uninstall script to remove a pacman-managed installation.

Build from the supplied packaging bundle with `makepkg` as a normal user; install the resulting package with `sudo pacman -U <package-file>`. Launch `streamcontrol` or select StreamControl in the application menu. Remove with `sudo pacman -R streamcontrol`; settings remain. Manual source installation remains available via `streamcontrol/install.sh [--autostart]` with dependencies already installed.

Live meters use local capture processes; microphone monitoring is opt-in. Routing fallback is best effort, not a privacy guarantee. See [application documentation](streamcontrol/README.md) and [changelog](CHANGELOG.md).
