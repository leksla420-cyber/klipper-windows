# Klipper for Windows

**[Русская версия](README.ru.md)**

Run the Klipper 3D printer host software natively on Windows, together with
Moonraker and the Fluidd web interface. There is no Raspberry Pi, WSL,
virtual machine or Docker involved: you unzip a folder and start `Klipper.exe`.

> **Unofficial project, beta.** This is a port of
> [Klipper](https://github.com/Klipper3d/klipper) and
> [Moonraker](https://github.com/Arksine/moonraker) that is not affiliated
> with or supported by their authors. Please don't ask the Klipper or
> Moonraker developers about problems with this port. Open an issue here
> instead.

## What you get

- **Klipper host (klippy) on Windows.** It talks to the printer's board over USB
  serial, so the board needs normal Klipper firmware.
- **Moonraker and Fluidd.** Fluidd opens in its own window (Edge app mode),
  and you can also reach it from a phone on the same network.
- **Portable.** Python 3.13 and all packages are inside the folder, so nothing
  gets installed and no internet is needed. The folder can live on any drive
  or a USB stick.
- **No console windows.** Klipper and Moonraker run in the background and
  stop when you close the Fluidd window. If a print is running, it asks
  first, and the print can continue in the background.
- **Or with a tray icon** (the `-tray` archive): Klipper keeps running until
  you click *Exit* in the icon's menu. See below.
- **Print from any folder.** Drop a `.gcode` file on `Klipper Print.exe`.
- **Linux configs work without edits.** See below.
- **The PC does not go to sleep** while a print is running or the printer is
  active.
- **Printer switched off and on:** Klipper reconnects by itself when the
  board is back, also when Klipper was started while the printer was off.
- **Slicer upload.** OrcaSlicer and PrusaSlicer can send files with
  host type *Octo/Klipper* (OctoPrint-compatible API).

## Tested on

- Portable version on Windows 10 22H2, BTT SKR Pico (RP2040), real prints.
- Windows 8.1 (an old laptop): Klipper and Moonraker run. See the notes
  for Windows 8.1 below.
- Other boards and setups: please report how it works.

## Requirements

- Windows 10 or 11, 64-bit.
- A printer board flashed with Klipper firmware, connected by USB.
  Building and flashing the firmware is done as described in the Klipper
  docs. The `make` part needs Linux or WSL, once.
- Microsoft Edge (preinstalled) or Google Chrome for the app window.
  Any browser works at `http://127.0.0.1:7125`.

### Windows 8.1

Windows 8.1 works too. It needs three extra things:

- **The Universal C Runtime** that Python needs: Windows update KB2999226,
  or the *Visual C++ Redistributable 2015-2022 (x64)* from Microsoft.
  `Klipper.exe` tells you if it is missing.
- **A USB serial driver for the board.** Windows 8.1 has no built-in driver
  for Klipper's USB serial port. Install the **USB Serial (CDC)** driver for
  the board with [Zadig](https://zadig.akeo.ie): *Options → List All
  Devices*, pick the board, choose *USB Serial (CDC)*, then *Install
  Driver*. If the board is plugged in without a driver, Fluidd says so.
- **A browser other than Internet Explorer.** The last Chrome, Edge and Opera
  for Windows 8.1 (version 109) and Firefox ESR 115 work: the package adds
  the few newer browser functions that Fluidd needs. Internet Explorer
  can't run Fluidd. Without Edge or Chrome, Fluidd opens as a tab in the
  default browser. Klipper then stops when that whole browser window is
  closed, not when only the tab is closed.

## Quick start

1. Download `klipper-windows-<version>.zip` (or `-tray.zip`, see below)
   from [Releases](../../releases). Unzip the **whole** archive, for example
   to `D:\klipper-windows`.
2. Power on the printer and start **`Klipper.exe`**.
   - SmartScreen may say "Windows protected your PC" because the small exe
     files are not signed. Click *More info*, then *Run anyway*.
   - If Windows asks about the firewall for Python, allow *private
     networks*. This is only needed for access from a phone.
3. Fluidd opens and a `printer_data` folder (config, gcodes, logs) is created.
4. Put your printer config in place: in Fluidd go to *Configuration*, upload
   `printer.cfg`, then *Save & Restart*. Examples for many boards are in
   `klipper\config`.
5. When Fluidd shows **Ready**, you are done.

| Program | What it does |
|---|---|
| `Klipper.exe` | Starts Klipper and Moonraker in the background and opens Fluidd. If Fluidd is already open, it brings that window to the front. Closing the Fluidd window stops Klipper and Moonraker (during a print it asks first). |
| `Klipper Print.exe` | Prints a G-code file from any folder. Drag the file onto it, or start it and pick the file. It shows the slicer time and filament and asks for confirmation. Then it copies the file to the printer, starts the print and opens Fluidd. |
| `Klipper Stop.exe` | Stops everything. If a print is running it asks first, then turns off the heaters, fan and motors. |

To make desktop shortcuts: right-click the exe, then *Send to* → *Desktop
(create shortcut)*. You can drop files on the shortcut too.

### Tray icon version (`-tray`)

Everything is the same, but a Klipper icon appears next to the clock
(Windows may put it under the "hidden icons" arrow; you can drag it onto the
taskbar). Closing the Fluidd window does not stop anything: Klipper and
Moonraker keep running until you click *Exit*.

- Hover over the icon: printer state and print progress.
- Click: open Fluidd.
- Right-click: menu.
  - *Open Fluidd*, *Print a file...*, *printer_data folder*.
  - *Restart Klipper and Moonraker*. If the board is in shutdown, it also
    does a FIRMWARE_RESTART after the restart.
  - *Stop when the Fluidd window is closed*: a check mark gives you the
    behaviour of the standard version. The choice is saved in
    `printer_data\launcher_settings.json`.
  - *Exit (stop Klipper)*: stops everything. If a print is running, it asks
    first.
- Notifications: print finished, print stopped, shutdown, printer back
  online.

`Klipper Stop.exe` also stops everything and removes the icon.

## Using a printer.cfg from Linux (and back)

A `printer.cfg` from a Raspberry Pi or any Linux host can be uploaded as-is.
The file itself is never changed, so it keeps working on Linux. At load
time on Windows:

| In the config | On Windows |
|---|---|
| `serial: /dev/serial/by-id/usb-...` | Matched to a COM port by the USB serial number. If the config comes from another board, the only connected Klipper board is used. |
| `/dev/ttyACM0`, `/dev/ttyUSB0`, `/dev/serial/by-path/...` | The single matching USB board. If several boards match, Fluidd shows the list of COM ports. |
| `/home/<user>/printer_data/...`, `~/klipper_config`, `~/gcode_files` | Mapped to this installation's `printer_data` folder. |
| missing `[include mainsail.cfg]` / `client.cfg` / `fluidd.cfg` | The bundled client macros are used instead. |
| other missing include files (KAMP, timelapse, ...) | Skipped, with a warning. |
| `[mcu rpi]` (Linux host MCU) and everything on its pins (ADXL345, sensors, `resonance_tester`) | Skipped, with a warning. |
| `temperature_host`, `gcode_shell_command` and other modules that are not part of Klipper | Skipped, with a warning. |
| `restart_method: rpi_usb` | `command` is used instead. |

All warnings are shown in Fluidd. `SAVE_CONFIG` writes Linux line endings.
To keep a config usable on both systems, use `serial: /dev/serial/by-id/...`
rather than `COM5`.

## Slicers and phone

- **OrcaSlicer and other slicers:** in the printer connection settings, choose
  host type **Octo/Klipper** with address **127.0.0.1:7125**.
- **Phone or other PC:** open `http://<PC IP address>:7125` on the same
  network. Run `ipconfig` to see the IP.

## Limitations

- **CAN bus boards** (`canbus_uuid`) are not supported. Use USB.
- **A board on the Raspberry Pi's own UART** (`/dev/ttyAMA0`) has to be
  connected by USB, with USB firmware.
- **Linux host MCU features** (Pi GPIO, ADXL345 on the Pi's SPI) are not
  available. A USB accelerometer board with Klipper firmware works like any
  other MCU.
- **Host reboot/shutdown buttons** in Fluidd are disabled on purpose.
  Moonraker's update manager and system service control are not available:
  updates come as a new zip.
- **Windows Update may restart the PC.** Set active hours, or pause updates
  for long prints.
- **Webcams** are not set up automatically. Fluidd can show any MJPEG or
  WebRTC stream URL.
- **One copy at a time.** Only one copy can run at a time, because it uses
  ports 7125 and 7126.

## Updating

Unzip the new version over the old folder and replace the files. Your
`printer_data` folder is not part of the zip and stays as it is.

## Troubleshooting

- **Logs:** `printer_data\logs`: `klippy.log`, `moonraker.log`, `launcher.log`,
  and `*_console.log` for crashes during start-up.
- **"Unable to connect"**: check the USB cable and that the printer is on,
  then use *FIRMWARE RESTART* in Fluidd.
- **Language:** messages follow the Windows display language (Russian or
  English). To force one, set the environment variable `KLIPPER_LANG=en`
  or `ru`.
- **G-code console without Fluidd:** `tools\gcode_console.bat`.

## How it works

| Part | Change for Windows |
|---|---|
| Klipper | The serial I/O and event loop in `klippy/chelper` use Win32 overlapped I/O and a 1 ms poll timer instead of `epoll`. The C helper is cross-compiled with MinGW-w64 to `c_helper.dll`. The API socket is TCP `127.0.0.1:7126` instead of a unix socket. `klippy/wincompat.py` holds the Linux config compatibility, `extras/windows_sleep.py` blocks system sleep while the printer is active, and `extras/windows_reconnect.py` reconnects when the printer is switched on again. |
| Moonraker | asyncio Proactor loop, TCP connection to Klipper, a polling file watcher instead of inotify, PyNaCl instead of libnacl, a pure-Python multipart parser, and Windows system info. It also serves Fluidd from `web_root`. |
| Launcher | `windows/klipper_launcher.py` starts and stops the hidden processes, prepares `printer_data`, handles printing and the tray icon, and stops everything when the Fluidd window is closed. The `-tray` version is switched on by `windows/defaults.json`. The three exe files are tiny C programs (`windows/stub`) that start it with the bundled Python. |
| Fluidd | Unchanged v1.38.1, plus `windows-polyfills.js` (`windows/fluidd`): a few newer browser functions for the older browsers of Windows 7/8.1. |

The changes are kept as patches against pinned upstream commits in
`patches/`.

## Building a release

On Linux, with git, curl, unzip, Python 3.13 + pip + Pillow and MinGW-w64:

```
scripts/build_release.sh 0.1.0
```

This clones Klipper and Moonraker at the pinned commits, applies the
patches, builds `c_helper.dll` and the exe files, downloads Fluidd,
fluidd-config and portable Python from NuGet, installs the Python packages
and writes `dist/klipper-windows-0.1.0.zip` and
`dist/klipper-windows-0.1.0-tray.zip`.

## License

GNU GPLv3, like Klipper and Moonraker (see `LICENSE`). Fluidd and
fluidd-config are GPLv3 as well. The source of everything in the release
zip is in this repository and the linked upstream projects.

## Credits

[Klipper](https://github.com/Klipper3d/klipper) by Kevin O'Connor and
contributors, [Moonraker](https://github.com/Arksine/moonraker) by Eric
Callahan and contributors, [Fluidd](https://github.com/fluidd-core/fluidd)
and [fluidd-config](https://github.com/fluidd-core/fluidd-config) by the
Fluidd team.
