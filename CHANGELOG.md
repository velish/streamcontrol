## v0.9.0-beta.1 - First Public Beta

- First public distribution candidate.
- Preserves the tested v0.6.0 application functionality.
- Adds source SPDX licence identifiers.
- Updates third-party dependency notices.
- Retains genuine application demonstration screenshots.
- Prepares Arch Linux native distribution.
- Includes source distribution and SHA-256 checksums.
- No new application features.

Initial supported environment: Arch/Garuda Linux,
PipeWire, WirePlumber and KDE Plasma Wayland.

Other desktop environments and distributions remain
subject to additional compatibility testing.

# v0.6.0 — distribution candidate
- Native Arch packaging, desktop launcher and original mixer SVG icon.
- Shared icon for application, header and tray; manual installer updated.
- No audio engine changes intended. Native package acceptance pending.

# v0.5.0 — development candidate
- Bound JSON imports and validate configuration, profiles and backup icon dimensions.
- Use atomic writes for settings, routes, preferences and application lists.
- Retry failed meter processes after five seconds; quit when no system tray is available.
- Central version definition; XDG-aware manual installer and uninstall helper.
- Autostart opt-in for new installs; existing entries retained.
- GPL-3.0-or-later selected by publisher velish.

Live audio, KDE integration, installation upgrades, privacy and device recovery still require acceptance testing. Routing privacy remains best effort. Invalid settings are ignored and may be replaced by subsequent saves. The 150% import limit rejects older settings above that level. Backup PNG validation checks header/dimensions, not full decoding. No donation provider selected. No publication performed.
