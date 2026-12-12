# Pulsar Control for Linux

A small Linux desktop application and CLI for the HATOR Pulsar Wireless mouse (USB IDs `258a:002e` and `258a:002f`). It uses Python's standard library for HID access and Tkinter for the GUI.

Two host-side daemons work alongside it, and they are the only background processes involved:

- **macrod**: the separate macro engine (Macrod project, C). It plays macros that are bound to mouse buttons.
- **gesture daemon**: built into `pulsar.py` (`hator-pulsar gesture`). Hold a trigger key and swipe to run a command.

> **Required for macros:** macro playback needs my own macro engine, **macrod** ([Macrod](https://github.com/DecimusMM/Macrod)), installed separately. Without it, everything else (DPI, polling, lighting, buttons, gestures) still works, but macros will not run. Build `macrod`, put it in `~/.local/bin`, and follow Macrod's `INSTALL.md` for the uinput and udev setup.

> **Hardware note:** this is a reverse-engineered, community tool, not HATOR software. DPI/polling writes and the listed button encodings have supporting observations; several LED effects and parts of the button protocol are not vendor-certified. Test on your own device before relying on a setting.

> **Disclaimer:** All files in this repository (except the unmodified vendor installer in `windows/`) were created and are provided by the project author, not by HATOR. This project is not affiliated with, endorsed by, or in any way associated with HATOR or the manufacturer of the device's controller.

## Highlights

- Dark, keyboard-friendly desktop interface with DPI/polling, lighting, button mapping, macro, and gesture pages.
- Profile backups created before profile writes, followed by a read-back check.
- Preflight validation before writes, safer config/backup files, and clear warnings where the hardware cannot report its state.
- CLI dry-run behavior remains the default for write commands; writes require `--write`.
- The GUI starts macrod and the gesture daemon when needed (unless they are already running). Both keep running after the GUI closes.

## Requirements

- Linux with `hidraw` support and a compatible HATOR Pulsar device/receiver.
- Python 3.
- Tkinter (`tk` on Arch Linux).
- Optional macros: the `macrod` binary (see [Macrod](https://github.com/DecimusMM/Macrod)) with access to `/dev/uinput` and the mouse's `/dev/input/event*` nodes.
- Gestures need nothing extra: the daemon reads the mouse's hidraw nodes, which the udev rule below already grants.

On Arch Linux:

```sh
sudo pacman -S python tk
```

Do not run the whole GUI as root as a permissions shortcut. Install the udev rule below, reconnect the mouse, or log out/in if the access ACL does not update.

## Project layout

- `src/` — Linux application (CLI, GUI, macrod client), launchers, udev rule, desktop entry, and `PKGBUILD`
- `windows/` — unmodified vendor installer, redistributed with permission (see `windows/README.md`)
- `docs/` — reverse-engineering and development notes

## Run from a checkout

```sh
./src/hator-pulsar-gui
```

CLI examples:

```sh
./src/hator-pulsar list
./src/hator-pulsar info
./src/hator-pulsar dump
./src/hator-pulsar set-rate 1000       # dry run only
./src/hator-pulsar --write set-rate 1000
```

The command-line option order follows argparse: global options such as `--write` go before the subcommand.

## Arch package

The `PKGBUILD` in `src/` builds a local package:

```sh
cd src
makepkg -si
```

The package installs these commands:

- `hator-pulsar` — CLI
- `hator-pulsar-gui` — desktop UI

macrod is not part of this package. Install it from Macrod. The GUI looks for it on `$PATH`, in `~/.local/bin`, and in `/usr/lib/hator-pulsar/`.

It also installs a desktop entry and `/usr/lib/udev/rules.d/70-hator-pulsar.rules`.

## Safety and limitations

### Profile settings

Before writing a profile block, the app stores the original HID report in `~/.config/pulsar-linux/backup-*.bin`. It validates the expected profile markers and reads the profile back after writing. A mismatch stops the second (button matrix) write, but cannot automatically roll back a firmware write that already happened.

### Button mappings

The mouse does not provide a verified read-back operation for its complete button matrix. The tool uses the last matrix it wrote, or vendor configuration defaults when no local copy exists. Applying a changed map writes all 20 slots; the GUI displays the eight physical buttons exposed by the current hardware notes. A local backup is made before replacing the saved matrix, but a locally remembered/default map is not proof of the map actually stored in the mouse. The app requires at least one left-click assignment.

### Lighting

The controls intentionally expose speed only for effects with observed working ranges and colors only for Breathing and Flicker, based on the supplied hardware notes. Do not assume undocumented firmware fields behave like the vendor app.

### Macros (macrod)

Macros are host-side actions, not mouse firmware features. They are stored in `~/.config/macrod/macros.conf` and played by macrod. Each macro gets a trigger key (F13–F24). Map a button to `macro:NAME` on the Buttons page and apply: the mouse then sends that trigger key, and macrod plays the macro.

When the GUI opens it starts macrod, unless macrod is already running (for example, as the `macrod.service` systemd user service). **Start / restart** on the Macros page relaunches it after a permission fix. macrod keeps running after the GUI closes. Its log is `~/.config/macrod/macrod.log`. For the script syntax, see the macrod documentation in Macrod.

On first start, any old `~/.config/pulsar-linux/macros.json` is imported into `macros.conf` once, and the old file is renamed to `macros.json.migrated`.

Macro `exec` steps run shell commands as your logged-in user. Only use macro definitions you trust.

### Gestures

Gestures are host-side too, and they are read-only on the mouse. Assign the trigger key (for example `key:f24`) to a button, then hold that button and swipe left or right to run the configured command, such as switching workspaces. Configure gestures on the GUI's Gestures page or from the CLI:

```sh
./src/hator-pulsar gesture run --debug      # foreground, prints what it sees
./src/hator-pulsar gesture status|reload|stop
```

The daemon reads the mouse's keyboard and mouse hidraw interfaces without grabbing them, so the cursor and the key still work normally. If gestures are enabled, the GUI starts the daemon when it opens.

## User data and backups

All local state is kept under `~/.config/pulsar-linux/`:

- `backup-*.bin` — raw profile reports before writes
- `buttons-pN.json` — last locally remembered button matrix for profile N
- `buttons-backup-*.json` — previous locally remembered map before a changed map is written
- `gesture.json`, `gesture.log`, `gesture.pid` — gesture daemon config, log, and pid file

macrod keeps its own state in `~/.config/macrod/` (`macros.conf`, `macrod.log`).

The tool does not upload configuration or mouse data.
