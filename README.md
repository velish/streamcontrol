<p align="center"><img src="streamcontrol/streamcontrol.svg" width="96" alt="StreamControl logo"></p>

# StreamControl

**Your audio. Your rules.**

Persistent per-application audio management for Linux, built for PipeWire. Set volumes for remembered applications even when they are not playing, and restore preferences when playback begins.

**Current release:** v0.9.0-beta.1 (Public Beta) · GPL-3.0-or-later · Developed by velish

<p align="center"><img src="docs/screenshots/01-mixer-native.png" width="440" alt="StreamControl mixer with active and inactive applications"></p>

## Features

- Persistent application volume and mute controls, search, favourites and identity grouping.
- Per-application output routing and default output/microphone selection.
- Optional local live audio meters, with separate microphone monitoring permission.
- Named audio profiles, configuration backup and restore, and tray controls.
- Local game icon and location discovery for Steam, Proton, Wine and Bottles (best effort).
- Native, dark and light themes, compact cards and custom accent colours.
- No mandatory account, subscription or application telemetry.

| Devices | Routing | Light theme |
| --- | --- | --- |
| ![Devices](docs/screenshots/02-devices.png) | ![Routing](docs/screenshots/03-application-routing.png) | ![Light](docs/screenshots/06-mixer-light.png) |

[Full screenshot gallery](docs/screenshots/README.md)

## Installation

Initially tested on Garuda Linux, KDE Plasma Wayland, PipeWire and WirePlumber. Other distributions and desktops are not yet validated. See [installation](docs/INSTALLATION.md) for native Arch packaging and source installation. The first public beta is available from
[GitHub Releases](https://github.com/velish/streamcontrol/releases).

The validated Arch package is `streamcontrol-audio`
(version `0.9.0beta1-3`). Select the Arch Packaging Revision 3
release when available.

The application executable remains `streamcontrol`.

AUR publication is pending. The unrelated
`streamcontrol-git` package is not part of this project.

## Known limitations

StreamControl must be running to apply saved overrides. Very short notifications may play before an override is applied. Native streams not exposed through Pulse compatibility may not be controllable. Multiple streams can share an application identity. Device fallback and mute are best effort, not a guarantee of confidential playback. Game discovery can require a manually selected location. KDE Wayland monitoring depends on window-state availability. Gaming performance impact has not been conclusively established.

[Usage](docs/USAGE.md) · [Troubleshooting](docs/TROUBLESHOOTING.md) · [Privacy](PRIVACY.md) · [Changelog](CHANGELOG.md)

## Contributing and support

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). All features are free; optional donations are planned. No donation provider has been selected.

## Licence

GPL-3.0-or-later. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).


## Third-party trademarks and artwork

Third-party application names, logos and icons shown in
screenshots belong to their respective owners and are
displayed for illustrative purposes.

StreamControl is an independent project and is not
affiliated with or endorsed by those companies.

Proprietary application icons are not bundled as
StreamControl application assets.
