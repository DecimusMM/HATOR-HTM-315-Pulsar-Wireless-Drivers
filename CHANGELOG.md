# Changelog

## Unreleased

- Added a non-affiliation disclaimer (README, LICENSE) and `windows/README.md` with the redistribution permission and the installer's checksum.
- Macros are now played by the external `macrod` daemon (Macrod); `macrod_client.py` replaces the old python-evdev listener (`pulsar_macros.py`) and the `hator-pulsar-macros` command. Old `macros.json` files are imported once.
- Host-side daemons are now limited to macrod and the built-in gesture daemon (`hator-pulsar gesture`).
- Restructured the repository: application in `src/`, vendor Windows software in `windows/` (now tracked, redistributed with HATOR's permission), notes in `docs/`. Removed the unit tests and the reverse-engineering emulator script.

## 0.3.1

- Automatically start the host-side macro listener after the GUI successfully connects to the mouse.
- Stop the listener when the GUI closes, and retain a Start / restart control for recovery.
- Show a friendly status when the optional `python-evdev` dependency is missing.
- Update the macro help text and installation notes to remove the manual-start requirement.


## 0.3.0

- Reworked the Tkinter UI with a consistent dark theme, clearer groups, staged-change status, and connection/profile information.
- Added a listener start/stop control to the GUI and safer listener diagnostics.
- Added preflight validation before writes, a confirmation before writing the full button matrix, and separate local backups for button maps.
- Made JSON config updates atomic and restrictive by default; profile backups no longer rely on second-level timestamps.
- Corrected the udev product-ID match and completed the Arch package contents and launchers.
- Added hardware-free unit tests and CI checks.
