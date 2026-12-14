# Installation

StreamControl is free and open source.

Application version: v0.9.0-beta.1.

The validated Arch package is `streamcontrol-audio`,
version `0.9.0beta1-3`.

The application executable remains `streamcontrol`.

## Native Arch / Garuda installation

Visit [GitHub Releases](https://github.com/velish/streamcontrol/releases)
and select the Arch Packaging Revision 3 release when available.

Download the following files into the same directory:

- streamcontrol-audio-0.9.0beta1-3-any.pkg.tar.zst
- SHA256SUMS

Verify the downloaded package:

    sha256sum --ignore-missing -c SHA256SUMS

Confirm that the native package is explicitly reported as OK.

The package is unsigned. Checksums verify integrity but
do not authenticate the publisher.

Do not disable your system's package signature policy.

Quit any running StreamControl instance before installation.

Install the package:

    sudo pacman -U ./streamcontrol-audio-0.9.0beta1-3-any.pkg.tar.zst

Launch from the application menu or run:

    streamcontrol

Native installation does not enable autostart.

## Runtime dependencies

Required Arch packages:

- python
- pyside6
- libpulse
- pipewire
- pipewire-pulse
- wireplumber
- python-dbus
- hicolor-icon-theme

Optional packages:

- icoutils: Windows executable icon extraction
- alsa-utils: hardware audio diagnostics

Use your distribution's supported update procedure.
Avoid partial Arch Linux upgrades.

## Upgrading an existing installation

Quit StreamControl and back up your configuration.

The default configuration directory is:

    ~/.config/streamcontrol

For an existing configuration directory, create a private backup:

    umask 077
    tar -C "$HOME/.config" -czf "$HOME/streamcontrol-config-$(date +%Y%m%d-%H%M%S).tar.gz" streamcontrol

Users of streamcontrol-audio revision 2 can upgrade directly
using the revision 3 native package.

Users of the original streamcontrol package must migrate
to the renamed package.

Inspect the installed package first:

    pacman -Qi streamcontrol

Only if it is the original package from this project,
remove it using:

    sudo pacman -R streamcontrol

Then install the new native package using the command above.

Review all proposed package removals carefully.

Do not force package removal or overwrite unrelated files.

The unrelated streamcontrol-git package is not part
of this project.

Do not delete your StreamControl configuration directory.

Remove older manual installations using their matching
uninstall script before installing the native package.

Do not use the manual uninstaller for pacman-managed files.

## Building the Arch package

Install the required Arch build tools, including base-devel,
using your distribution's supported package management procedure.

Copy the files from packaging/arch into a writable
build directory.

Review the PKGBUILD before executing it.

The recipe downloads the original public beta source archive
and verifies its SHA-256 checksum.

As a normal user, run:

    makepkg --verifysource
    makepkg --cleanbuild --syncdeps

The recipe includes the offline automated test suite.

Install the resulting package using pacman -U.

The packaging recipe is licensed under 0BSD.
The application remains GPL-3.0-or-later.

## AUR availability

AUR publication is pending.

Do not attempt installation through an AUR helper until
publication of streamcontrol-audio has been confirmed.

The unrelated streamcontrol-git package is not this project.

## Removing the native installation

Quit StreamControl completely, then run:

    sudo pacman -R streamcontrol-audio

Personal settings remain in the configuration directory.

## Source installation

Obtain the original public beta source archive from:

https://github.com/velish/streamcontrol/releases/tag/v0.9.0-beta.1

Verify the published SHA-256 checksum before extraction.

With the required runtime dependencies installed,
from the extracted source directory:

    cd streamcontrol
    python -B streamcontrol.py

After quitting the test instance:

    bash install.sh

Use bash install.sh --autostart only if login startup
is wanted. Existing autostart entries may be retained.

Launch from the desktop menu.

Remove a manual installation using bash uninstall.sh
from the matching source directory.

Do not run the application or manual installer as root.

## Compatibility

The native package has been built and tested in a clean
Arch Linux environment.

Live application acceptance has been completed on Garuda
Linux with KDE Plasma Wayland, PipeWire and WirePlumber.

Other desktop environments and distributions have not
undergone equivalent live compatibility testing.
