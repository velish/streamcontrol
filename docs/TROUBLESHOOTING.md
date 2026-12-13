# Troubleshooting

Check `pactl info`, `pactl list short sinks`, and `systemctl --user is-active pipewire pipewire-pulse wireplumber`. Do not restart audio services during important calls. If meters are unavailable on KDE Wayland, check python-dbus and KWin availability. If game discovery is ambiguous, set the application location manually. If settings fail to load, preserve a copy before changing them. Use Settings → Audio diagnostics and review exports before sharing; they can contain device identifiers, paths and application names.

Report the application version, distribution, desktop/session type, PipeWire/WirePlumber versions, reproduction steps and expected/actual behaviour. Do not upload private configuration or raw audio.
