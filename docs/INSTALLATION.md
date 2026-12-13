# Installation

## Native Arch / Garuda

Use the verified package from the project release when available. Check its SHA256 against the published checksum before installing. Checksums alone do not authenticate the publisher.

```sh
sudo pacman -U ./streamcontrol-0.6.0-1-any.pkg.tar.zst
streamcontrol
```

For local builds, use the matching source archive alongside `packaging/arch/PKGBUILD` in a writable build directory. Run `makepkg --verifysource` then `makepkg --cleanbuild` as a normal user. The current recipe expects the original matching source tarball; it is not yet an AUR recipe.

Dependencies: python, pyside6, libpulse, pipewire, pipewire-pulse, wireplumber, python-dbus. Build tools: base-devel. Optional: icoutils and alsa-utils. Use your distribution's supported package update procedure; avoid partial Arch upgrades.

Quit existing instances and back up settings before upgrading. Remove an older manual installation using its matching uninstall script before installing the native package. Do not use the manual uninstaller for pacman-managed files.

Remove native installation: `sudo pacman -R streamcontrol`. Personal settings remain. Native installation does not enable autostart.

## Source installation

With the above runtime dependencies installed, from the repository root:

```sh
cd streamcontrol
python -B streamcontrol.py
# After quitting the test instance:
bash install.sh
```

Use `bash install.sh --autostart` only if you want login startup. Existing autostart entries may be retained. Launch from the desktop menu. Remove with `bash uninstall.sh` from the matching source directory. Do not run the application or manual installer as root.

Settings are normally under `~/.config/streamcontrol`. Back up before migration. No compatibility claim is made for other distributions yet.
