# StreamControl 0.1 prototype
Native Qt 6 mixer for KDE. Reads WirePlumber saved playback entries without modifying them. Stores independent overrides in ~/.config/streamcontrol/settings.json and applies them via pactl when matching playback streams are detected. No virtual devices or root runtime. No telemetry.

Install dependency: sudo pacman -Syu --needed pyside6
Run bash install.sh, or test with python streamcontrol.py before installing. Installer enables login autostart. Quit from tray to stop enforcement. Remove autostart file to disable startup.

Limitations: 400 ms polling may miss short notification streams or allow their initial sound before override. Matching is by application name or notification role; voice and notifications may share a key. Native PipeWire-only streams not exposed through pactl are not controlled. Overrides apply on stream creation, not continuously; existing streams are adjusted when changing a slider. Forget override stops future enforcement but does not restore previous volume. Saved state is read-only; overrides require the app running. Tested for Python syntax only, not on a live KDE/PipeWire desktop. Existing Discord/Teams settings are not changed until you adjust a control.

Uninstall: quit app, remove ~/.local/share/streamcontrol, ~/.local/share/applications/streamcontrol.desktop and ~/.config/autostart/streamcontrol.desktop. Optionally remove ~/.config/streamcontrol. Existing live volume changes may remain saved by WirePlumber.

## v0.2
Quit the old tray instance before launching. Existing settings.json is retained.
Active streams appear first, then inactive applications, alphabetically within each section.
Search filters both sections. The ellipsis toggles hiding; use Hidden applications to restore entries.
The undo icon forgets the override (does not reset live volume). Event-driven pactl subscription with five-second fallback replaces 400 ms polling. Very short notifications can still escape detection. Icons are theme lookups with generic fallback. No direct WirePlumber writes. Runtime KDE testing remains required.
Arch dependency: `sudo pacman -Syu --needed pyside6`.

## v0.3 device management
Select default playback and microphone devices at the top. All device volumes opens a snapshot of available devices with individual mute and volume controls. Each application has a persistent routing selector: Automatic leaves routing to the system, Always follow default explicitly moves streams to the default, or choose a named output. Missing preferred outputs fall back to the system default and are restored when available. This may expose audio on speakers; privacy mute fallback is not implemented. Routes are stored separately in routes.json; existing settings and hidden entries are unchanged. Quit previous versions before launching. Device names are stable Pulse sink names where available; hardware profile changes can change these names. Live testing is required. No per-application microphone routing or Bluetooth profile switching yet.

## v0.3.1
Independent device refresh on events and every second; signal-blocked external slider updates, live device sliders, master mute, optional output amplification, unavailable port filtering, diagnostics export. Existing settings and routes retained. Routing fallback remains system default; no privacy mute fallback in this build. Device dialog is a snapshot. Diagnostic export may contain device identifiers and application names; review before sharing. No system configuration changes. Live KDE/PipeWire testing required.

## 0.3.2
Hide/restore controls use explicit eye icons and accessible tooltips. No audio behaviour changes. KDE external synchronisation and saved routing remain under verification.

## 0.3.3
Direct default-device volume and mute queries on device events and a one-second fallback; independent of JSON volume parsing. Startup slider range changes no longer emit volume writes. Existing settings and visibility icons retained. Live KDE and media-key verification required.

## 0.3.4
Active application rows display live stream volume and mute. Existing saved overrides adopt external changes. New streams still restore saved overrides; multiple streams sharing an application use the first stream for display and persistence.

## v0.4.0 — interface development preview
- Mixer, Devices and Settings tabs; collapsible application sections; favorites pinned within each section; local desktop-entry icon lookup with theme fallback.
- Export and restore included configuration files (restore exits application; restart manually). Export a backup before restoring. Missing files in a backup are left unchanged.
- Audio engine and routing behavior retained from v0.3.4. Profiles, privacy-safe fallback, duplicate grouping, activity meters, tray expansion, notifications and PKGBUILD are deferred.
- Static checks only; PySide6 and live PipeWire unavailable in build environment.

## v0.4.1
Theme-native grouped controls, inline device cards (refresh on existing five-second device scan), local custom icons via right-click on application name. Custom icons are not included in JSON backups. Steam/Wine executable extraction and advanced settings remain deferred.

## v0.4.2 development preview
Settings → Manage application identities: select a primary and secondary identity, review suggested duplicates, confirm linking. Original secondary settings remain on disk. Unlink using the mapping list. Primary preferences take precedence when present; existing active streams may retain their live levels until adjusted or restarted.
Settings → Audio behaviour: default fallback remains the default. Alternative output is optional. Mute fallback is best effort (PipeWire can reroute before the application observes the event); it does not guarantee privacy. Reconnect restores routing but does not explicitly unmute a previously muted stream. Review mute before resuming playback. Alternative unavailable also requests mute. Do not rely on this feature for confidential audio.
Backups now include aliases, policy and custom PNG icons. Restore makes a local rollback directory before replacing included files; older backups remain supported. Restore merges included icons rather than deleting other icons. No automatic executable icon extraction in this release.

## v0.4.3 development preview
Profiles tab: capture current active and saved application settings, routing and default input/output volume and mute. Apply explicitly; unspecified application overrides remain, routes are replaced. Missing default devices reject application before writes. Audio commands are not transactional; failures may partially apply a profile. Tray offers profile switching, volume dialogs and output selection. No automatic profile application. Backups include profiles; shared validation before export and after write, rollback of touched files on restore failure, optional restart and error logging in streamcontrol.log. Existing backup format retained; old versions cannot restore backups containing profiles. Device card refresh and Steam icon extraction unchanged. Privacy mute remains best effort. Live Qt/PipeWire testing required.

## v0.4.4 — experimental live activity
Enable live audio meters in Settings. Monitoring is off by default for new installations; explicit meter and microphone preferences persist across launches in v0.4.6.1. The Mixer shows stereo output and up to eight application stream meters (grouped by maximum peak); Devices shows microphone activity only with separate permission. Requires `parec` from Arch's libpulse package. Temporary local PCM capture streams use 8 kHz signed 16-bit samples; no audio is saved. Meters stop when hidden/minimized or on other tabs. Peaks are approximate, not true-peak or calibrated clipping measurements. PipeWire per-stream monitor support must be tested on the target system. Device cards refresh every second while Devices is visible. Uncached icons are retried on active streams. Steam/Proton executable icon extraction, profile failure handling and rollback failure injection are deferred.

## v0.4.5
Appearance settings: native/dark/light palette, custom accent, compact cards,
segmented/continuous dBFS meters, selectable display floor and one-second peak
hold. The previous release already used logarithmic fill; this release makes
colour zones visible even when unlit. Meter thresholds remain absolute (-12 and
-1 dBFS); full-scale status is separate. Window geometry is saved on exit;
Wayland compositors may ignore position restoration. Appearance is included in
preferences.json backups. Monitoring and microphone capture remain opt-in per
launch. Steam icon extraction, profile failure recovery and rollback failure
injection remain deferred. Live Qt/PipeWire testing is required.

## v0.4.5.1
Theme correction: explicit Fusion style for Dark/Light, native style restoration, expanded palette roles, contrast-aware selection text, explicit meter track and label colours. No audio capture or routing changes. Native KDE styles may still override custom accents; live KDE verification required.

### v0.4.5.2
Custom Dark/Light themes use flat Qt stylesheets; Native restores the original style and stylesheet. Compact cards use smaller icons and meters, hide the scale legend, and collapse routing/reset/hide controls behind the ellipsis. Comfortable keeps those controls visible. No audio engine changes. Live KDE rendering and layout tests required.

### v0.4.5.3
Flat custom-theme dropdowns use bundled SVG chevrons; native theme unchanged. Installer copies both SVG assets.

## 0.4.6 reliability development build
- Profile application snapshots target device and active stream settings and attempts reverse-order recovery on command or configuration write failure. Recovery is best effort: stream/device disappearance, channel balance, concurrent external changes and abrupt process termination are not covered by a full transaction.
- Backup restoration snapshots all affected files, writes atomically per file, verifies bytes and attempts rollback on exceptions. Rollback directories contain numbered originals and a manifest. No crash recovery or multi-file atomicity guarantee.
- Offline failure-injection tests: `python test_recovery.py` (no live audio changes).
- Diagnostic log rotation: 1 MiB, three retained archives. Diagnostics include monitoring opt-in and capture PIDs. Capture shutdown waits up to one second per process and logs failure.
- Steam/Proton icon discovery, live lifecycle/privacy verification, measured overhead and broader configuration recovery remain outstanding.

## 0.4.6.1 monitoring preferences
Both monitoring checkboxes are saved immediately in preferences.json. Missing or non-boolean values default to off. Microphone capture still requires live meters enabled, separate microphone opt-in, and a visible Devices tab. Existing backups include these preferences; restoring a backup may restore a previous opt-in.

## v0.4.7 — local game icons
Local Steam library manifests and cached artwork, process Steam IDs and Proton/Wine executable paths are inspected on a background worker when a native icon is unavailable. Optional `wrestool` (Arch package `icoutils`) extracts executable icons; no extra dependency is required for Steam artwork. Manual icons and native icons take priority. Automatic cache is separate from backups and can be cleared in Settings. Game names are display-only; saved audio keys are unchanged. Discovery is best effort, particularly for non-Steam shortcuts and games without cached artwork. No network requests. Run `python test_game_icons.py` and `python test_recovery.py` for offline tests. Live Qt and Steam testing remains required.

## v0.4.7.1
Clear automatic icon cache disables discovery persistently, cancels queued jobs and waits for running jobs before removing the cache. Rebuild enables discovery again and checks running applications. Native and custom icons are unaffected. Hover over icons for source information; legacy cached icons have unknown provenance until rebuilt. Cache information reports image file count and total bytes including metadata. Wine drive mappings and known Bottles prefix paths are supported; sandboxed or inaccessible process metadata can still prevent discovery. Live Qt testing is required.

## v0.4.7.2
All volume sliders support direct track clicks. Application sliders commit on release, keyboard and wheel changes. Right-click an application name to browse its local directory. Active applications are resolved on demand; successfully browsed directories are remembered locally for inactive applications. Unknown paths are reported rather than opening a Wine runner. Local path history is not included in portable backups. Native applications may resolve to a shared executable directory such as /usr/bin.

### v0.4.7.3 — Application locations
Right-click an application name to browse, copy, manually set or reset its directory. Existing local-paths.json string entries are migrated in memory; manual and automatic paths are stored with source labels. Active streams are discovered in a separate single-worker queue; inactive lookup on demand checks same-user processes, desktop registrations, Steam manifests and bounded conventional Wine/Bottles folders. No recursive full-disk search or network access. Ambiguous or unknown locations require manual selection. Custom prefixes and nested Windows installations may not be discovered while inactive. Local paths remain outside portable backups. Reset forgets the saved path; later playback can rediscover it. Qt interaction requires live acceptance testing.

### v0.4.8.3 - KDE Wayland lifecycle correction

Development release.

- Optional native KWin D-Bus window-state provider.
- Single dedicated background worker.
- Automatic runtime window UUID discovery.
- Monitoring suspension on minimization and tray hiding.
- Automatic rediscovery after window recreation.
- Stale or unavailable KWin state suspends monitoring.
- Existing native Qt handling on other desktops.
- No additional audio devices or helper subprocesses.

KDE Wayland integration uses the optional Python dbus
module (python-dbus on Arch/Garuda). If unavailable,
live monitoring is suspended on KDE Wayland; mixer
and routing functionality remain independent.

Live acceptance and performance validation pending.

## v0.4.8.4 - Meter rendering optimisation

Development reference: SC-PERF-05H.6

- Cached bright and dimmed meter rendering layers.
- Suppressed repaint requests when visual state is unchanged.
- Suppressed redundant meter scale and status label assignments.
- Preserved original renderer as a compatibility fallback.
- Added bounded per-meter cache allocation.
- Preserved peak hold, colours, ranges and meter refresh rate.
- Preserved KWin window-state provider and microphone privacy logic.
- No PCM processing or monitoring topology changes.

Pre-patch candidate benchmark:
- Pixel equivalence: 384/384.
- Functional checks: 9/9.
- Forced rendering CPU reduction: 78.80% to 87.87%.

These results apply to the isolated candidate renderer.
Integrated v0.4.8.4 regression testing and live performance
acceptance remain outstanding.
