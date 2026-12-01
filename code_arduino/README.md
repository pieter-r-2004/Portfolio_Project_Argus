# ARGUS Arduino firmware

This folder is a VS Code + PlatformIO project using the Arduino framework for
an ESP32-S3 DevKit. Write your sketch in `src/main.cpp`; `setup()` and `loop()`
work as they do in Arduino IDE. The starter prints a status line once a second
at 115200 baud.

## Open and use

1. In VS Code, use **File > Open Folder** and select this `code_arduino` folder
   (the folder containing `platformio.ini`).
2. PlatformIO IDE and Microsoft C/C++ are already installed on this PC. Allow
   PlatformIO to initialize the project when it opens.
3. Edit `src/main.cpp`.
4. **Build:** press **Ctrl+Shift+B** (the default build task), **Ctrl+Alt+B**,
   or select **PlatformIO: Build** from the command palette (**Ctrl+Shift+P**).
5. Connect a USB data cable to the board's **UART / USB-to-UART** socket for the
   default `esp32s3` environment.
6. **Upload:** press **Ctrl+Alt+U**, or run **PlatformIO: Upload**.
7. **Serial monitor:** press **Ctrl+Alt+S**, or run **PlatformIO: Serial Monitor**.
   Expected output: `ARGUS ESP32-S3 ready | uptime: 1 s` (then increasing).

PlatformIO's checkmark, upload arrow, and plug buttons provide the same actions.
Use these commands for the firmware; the separate Code Runner extension's
**Run Code** button does not build an Arduino project.

## Which USB socket?

| Board socket | PlatformIO environment | Serial output |
| --- | --- | --- |
| UART / USB-to-UART | `esp32s3` (default) | USB-to-serial bridge |
| USB / native USB / OTG | `esp32s3-usb` | ESP32-S3 hardware USB CDC |

For the native USB socket, change `default_envs = esp32s3` to
`default_envs = esp32s3-usb` in `platformio.ini`. Keep PlatformIO's status-bar
environment selection on **Default**, or explicitly select the matching
environment there. Build and upload again after changing environments.

If upload cannot connect, hold **BOOT**, press and release **RESET / EN**, then
release **BOOT** and retry Upload. After the first native USB upload, press
RESET if the program does not start. Windows may assign a different COM port
after the board restarts.

Ports are detected automatically. If multiple serial devices are connected,
use **PlatformIO: New Terminal** and run `pio device list`, then uncomment and
set both `upload_port` and `monitor_port` in `platformio.ini`. Close other apps
using the port if upload or monitoring says it is busy. If no port appears,
check the USB data cable and Device Manager for the board's USB bridge driver.

## Board memory

The exact module variant has not been identified. This project uses PlatformIO's
standard `esp32-s3-devkitc-1` profile: **8 MB flash, no PSRAM enabled**. A marking
such as N8, N8R8, or N16R8 on the module identifies different memory variants.
Match flash, partition, and PSRAM settings to that marking before using the
extra memory. The starter does not require PSRAM.

## Files and libraries

- `src/main.cpp`: Arduino sketch and application code.
- `include/`: shared project headers.
- `lib/`: local libraries, each in its own subfolder.
- `platformio.ini`: board, USB profile, serial speed, and library dependencies.
- `.pio/`: generated build files; ignored by Git.

To move an existing `.ino` sketch, copy its code into `src/main.cpp`, keeping
`#include <Arduino.h>` at the top. In C++, declare helper functions before their
first use (or put their definitions above the caller). Keep one `setup()` and
one `loop()`. Add required libraries to `lib_deps` in `platformio.ini`; libraries
installed through Arduino IDE are not automatically project dependencies here.

The Espressif platform is pinned to version 7.1.2 for repeatable builds. It
uses Arduino-ESP32 2.0.17; code written specifically for Arduino-ESP32 3.x may
need changes or a different platform configuration.

## Terminal commands

Open **PlatformIO: New Terminal** so `pio` is available, then run:

```text
pio run                         # Build the default environment
pio run --target upload         # Build and upload the default environment
pio device monitor              # Open the serial monitor (Ctrl+C to exit)
pio device list                 # List connected serial ports
pio run --target clean          # Clean generated build files
pio run -e esp32s3-usb           # Build the native USB profile explicitly
```

In a regular Windows PowerShell terminal where `pio` is not on PATH, use:

```powershell
& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe" run
```

## References

- [PlatformIO in VS Code](https://docs.platformio.org/en/latest/integration/ide/vscode.html)
- [ESP32-S3 DevKitC-1 board profile](https://docs.platformio.org/en/latest/boards/espressif32/esp32-s3-devkitc-1.html)
- [Espressif USB CDC setup](https://docs.espressif.com/projects/arduino-esp32/en/latest/tutorials/cdc_dfu_flash.html)
- [Espressif platform releases](https://github.com/platformio/platform-espressif32/releases)
