# Release readiness

## Current application baseline

Application version: v0.9.0-beta.1.

The original public beta release and source archive
remain unchanged.

Original application release commit:

923d18ad85475a8eb2cb73253032a04c244c3aaa

## Arch Packaging Revision 3

- Package name: streamcontrol-audio
- Package version: 0.9.0beta1-3
- Architecture: any
- Application licence: GPL-3.0-or-later
- Packaging recipe licence: 0BSD

## Completed validation

- Original public beta release published.
- Original release assets verified through anonymous downloads.
- Hosted CI passed for the original public beta.
- Public source archive checksum verified.
- Clean Arch Linux package build completed.
- All 26 automated tests passed in the clean Arch build.
- Zero Namcap packaging errors.
- Eight Namcap warnings assessed as non-blocking.
- Clean Arch and Garuda-built application payloads matched.
- All 26 installed package entries verified.
- Configuration contents and permissions preserved during
  the revision 2 to revision 3 upgrade.
- All ten final live acceptance tests passed on Garuda KDE Wayland.
- AUR package namespace checked.
- AUR submission files prepared.
- Revised GitHub distribution assets prepared and checksummed.

Live acceptance results are operator-confirmed.

## Outstanding publication gates

- Commit and tag the packaging-only repository update.
- Verify hosted CI for the packaging update.
- Publish the revised native package through GitHub.
- Independently verify anonymous downloads of revised assets.
- Confirm private vulnerability reporting availability.

## Deferred or outstanding work

- AUR publication remains pending account registration.
- Recheck AUR namespace availability before submission.
- Native package signing has not been implemented.
- Additional desktop environments and distributions require testing.
- Gaming performance impact has not been conclusively established.
- Donation provider selection remains outstanding.

The dependency and artwork review is not a comprehensive
legal certification.

CI performs offline tests and syntax checks. It does not
perform live audio or cross-desktop acceptance testing.

Routing fallback is best effort and is not a guaranteed
privacy boundary.
