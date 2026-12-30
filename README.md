# AstroEQ Solar Auto Guider

[日本語](README_JA.md)

**Standalone Solar GoTo and Autoguiding Controller for AstroEQ**

AstroEQ Solar Auto Guider is a PC-free solar GoTo and autoguiding controller based on a Raspberry Pi single-board computer. It connects to an AstroEQ or Sky-Watcher equatorial mount motor controller via USB. It obtains the observing location and UTC from GPS, detects the Sun's center using a USB camera, and controls RA and DEC with guiding pulses.

The following image shows an example system configuration.

![AstroEQ Solar Auto Guider complete system](images/system.jpeg)

Across the top, from left to right: a USB GPS receiver, a USB camera attached to the solar guide scope, and the AstroEQ equatorial mount controller. Below them is the AstroEQ Solar Auto Guider developed in this project.

This is an independent, unofficial project. It is not affiliated with, endorsed by, or supported by AstroEQ, PHD2/OpenPHDGuiding, or Sky-Watcher.

### Update (December 30, 2026)

- Added automatic detection of standard and Right Arm AZ/EQ Dual Mode AZ-GTi firmware and automatic configuration of the DEC axis control direction for equatorial operation. Both older and newer firmware variants are supported. Motion is blocked if the firmware capability cannot be confirmed.
- Verified V3.40 Right Arm AZ/EQ Dual Mode on actual Raspberry Pi 3 and Pi 4 hardware. See Section 9.7 for the verification status of other firmware versions.
- Updated the installer to include automated firmware identification and axis-direction tests. Verified an upgrade installation on an existing Raspberry Pi 3 SD card and hardware operation after reboot.

### Update (December 22, 2026)

- Automatic detection of AstroEQ and Sky-Watcher mounts, with support for FTDI USB EQ Direct cables. Solar GoTo and autoguiding have been verified on the AZ-GTi in equatorial mode. Other Sky-Watcher models have not been hardware-tested.
- GPS and mount confirmation at startup, rotary-button calibration cancellation, and return to PRESS GOTO TO START after HOME.
- Improved guiding control, including predictive PE correction for AstroEQ: learning over three worm cycles, RA control with 15- and 8-arcsecond thresholds, and continued guiding corrections after RA WARN is displayed. Sky-Watcher supports conventional autoguiding, but predictive PEC is not supported in the current release. See [PEC details and planned model support](docs/PEC-TRIAL-EN.md).
- Guiding log CSV files retain only the latest session. Copy any logs you wish to keep before starting the next guiding session.

## Quick installation

The installer supports **Raspberry Pi Zero 2 W**, **Raspberry Pi 2 Model B**, **Raspberry Pi 3 Model B**, **Raspberry Pi 3 Model B Plus**, **Raspberry Pi 4 Model B**, and **Raspberry Pi 5 Model B**. The Pi 3 Model B Plus has software support and has passed automated tests. Hardware testing for that model is pending. See Section 6.1 for the results for each board. Debian 13 (Trixie) is required. Pi 2 uses **Raspberry Pi OS (32-bit)** (armhf, armv7l); the other supported models use **Raspberry Pi OS (64-bit)** (arm64, aarch64). Application operation has been verified on the Raspberry Pi 2 Rev 1.1.

1. In Raspberry Pi Imager, select the device entry for your board. Choose **Raspberry Pi 2** for Pi 2, or **Raspberry Pi 3** for either the Pi 3 Model B or Model B Plus.
2. Choose Debian 13 (Trixie) with Raspberry Pi Desktop: **Raspberry Pi OS (32-bit)** for Pi 2, **Raspberry Pi OS (64-bit)** for the other supported boards.
3. Configure networking and enable SSH in Imager, then write the OS to the microSD card and boot the Raspberry Pi.

Once the Raspberry Pi is online and Git is available, run:

```bash
git clone https://github.com/jun1wata/AstroEQ-Solar-Auto-Guider.git
cd AstroEQ-Solar-Auto-Guider
sudo bash install.sh
```

When the installer finishes successfully, follow the prompt to reboot. The AstroEQ Solar Auto Guider service starts automatically after reboot. To check the installation and connected hardware, run:

```bash
sudo bash /opt/astroeq-solar-auto-guider/scripts/verify_install.sh \
  --post-reboot --hardware
```

Before uninstalling, follow the normal shutdown procedure in Chapter 12 and verify that the mount is stationary.

```bash
sudo bash /opt/astroeq-solar-auto-guider/scripts/uninstall.sh --stop-active
```

See Chapters 6–8 for manual setup, device checks, and troubleshooting.

## 1. Controller

![AstroEQ Solar Auto Guider controller exterior](images/IMG_5224.jpeg)

A 128×128 OLED, status LEDs, GoTo and HOME switches, and a rotary encoder are housed in a single enclosure. At power-on, the Raspberry Pi starts the controller software. The system enters the Ready state after the required GPS, AstroEQ, camera, and solar-altitude checks are complete.

| Display or control | Function |
|---|---|
| OLED | Displays startup status, manual controls, guide menus, calibration status, settings, and guide camera images |
| Ready LED (green) | Lights when startup checks pass and solar GoTo is available |
| GoTo switch | Starts solar GoTo from standby |
| Tracking LED (blue) | Lights when the mount enters tracking mode |
| HOME switch | Stops tracking and returns to the position recorded immediately before GoTo |
| Rotary encoder | Selects manual motion, guiding functions, calibration, and settings; press the shaft switch to confirm |

The recorded HOME position is a motor-counter reference; the system does not support a sensor that detects an absolute home position.

## 2. Inside the Enclosure

![Inside the AstroEQ Solar Auto Guider enclosure](images/IMG_5226.jpeg)

The pictured enclosure houses a Raspberry Pi Zero 2 W, OLED module, front-panel controls, status LEDs, and wiring. With a different supported board, select an enclosure that fits the board and gives access to its ports. The GPS receiver, AstroEQ controller, and UVC USB camera connect through the Raspberry Pi's USB host interface.

This photograph documents the actual unit.

## 3. Hardware Used

| Item | Actual configuration |
|---|---|
| Computer | Raspberry Pi Zero 2 W (pictured), Pi 2 Model B, Pi 3 Model B or B Plus, Pi 4 Model B, or Pi 5 Model B. See Section 6.1 for test status. |
| Display | 1.5-inch OLED MC01506, 128×128, I2C address `0x3C` |
| Switches | GoTo switch, HOME switch, and push-button switch |
| Rotary encoder with push switch | EC12PLGRSDVF-D-25K-24-24C-31/0 |
| LEDs | Ready LED and Tracking LED |
| GPS | u-blox USB GPS, VID:PID `1546:01A7` |
| Mount controller | AstroEQ connected directly via USB serial |
| Guide camera | UVC USB camera |
| Main telescope | Telescope used for solar H-alpha imaging in the field test |
| Guide scope | Solar guide scope mounted on the same equatorial mount |

The source code recognizes the following AstroEQ USB IDs.

| AstroEQ USB interface | VID:PID |
|---|---|
| CH340-equipped controller | `1A86:7523` |
| Arduino Mega-equipped controller | `2341:0042` |

These IDs describe the device-detection paths used for the actual hardware; compatibility is not guaranteed for every controller using the same USB interface.

### 3.1 Auxiliary Parts, Power, and USB Connections

| Auxiliary part | Purpose and checks |
|---|---|
| microSD card | Boot media for the Pi. Verify capacity and model on the actual unit. |
| Pi power supply and power cable | Choose the connector and current rating for the board as listed below. |
| USB hub and micro-USB OTG adapter or host cable | Use an OTG adapter or host cable on the Zero 2 W. On boards with USB-A host ports, use a hub as needed. Verify the hub model, power arrangement, and connection hardware. |
| LED current-limiting resistors | One resistor per LED when driving LEDs directly from GPIO. Verify the resistor values on the actual unit. |
| 10 nF capacitors | One from encoder input A to GND and one from B to GND, two total. This wiring is documented in the stable source. |
| Enclosure, mounting hardware, and wiring | Secures and interconnects the Pi, OLED, LEDs, and controls. Verify actual component models. |

On Zero 2 W, connect the USB hub to the micro-USB data port through an OTG adapter or host cable. Use the separate `PWR IN` port to power the board. Pi 2 Model B, Pi 3 Model B and B Plus, Pi 4 Model B, and Pi 5 Model B use their USB-A host ports for the peripherals. Connect the AstroEQ USB serial interface, USB GPS receiver, and USB guide camera directly or through a suitably powered hub. Connect the mount drive power supply according to the AstroEQ and mount specifications.

| Board | Recommended power supply |
|---|---|
| Zero 2 W | 5.1 V / 2 A, micro-USB |
| Pi 2 Model B | 5 V / 2 A, micro-USB; use a powered USB hub as needed |
| Pi 3 Model B / Model B Plus | 5.1 V / 2.5 A, micro-USB |
| Pi 4 Model B | 5.1 V / 3 A, USB-C |
| Pi 5 | Official 27 W USB-C Power Supply (5.1 V / 5 A mode) |

For sustained camera capture on Pi 5, use an Active Cooler or a ventilated case with a fan. See Raspberry Pi's [power guidance](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-supply) and [fan options](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#raspberry-pi-5-fans).

## 4. Raspberry Pi GPIO Connections

All supported boards use the same 40-pin wiring below. GPIO identifiers are **BCM numbers**. The physical pin column refers to the position on the header.

| Part | BCM GPIO | Physical pin | Connection or function |
|---|---:|---:|---|
| Ready LED | GPIO21 | 40 | HIGH turns the LED on. Anode—470 Ω current-limiting resistor—GPIO21; cathode to GND. |
| Tracking LED | GPIO20 | 38 | HIGH turns the LED on. Anode—470 Ω current-limiting resistor—GPIO20; cathode to GND. |
| GoTo switch | GPIO22 | 15 | Contact between GPIO22 and GND; internal pull-up, active when connected to GND. |
| HOME switch | GPIO26 | 37 | Contact between GPIO26 and GND; internal pull-up, active when connected to GND. |
| Rotary encoder A | GPIO5 | 29 | Linux rotary-encoder overlay input; connect 10 nF between A and GND. |
| Rotary encoder B | GPIO6 | 31 | Linux rotary-encoder overlay input; connect 10 nF between B and GND. |
| Rotary encoder C | GND | 30 | Ground |
| Rotary encoder push switch | GPIO13 | 33 | Contact between GPIO13 and GND |
| OLED SDA | GPIO2 | 3 | I2C data |
| OLED SCL | GPIO3 | 5 | I2C clock |
| OLED VCC | 3.3 V | 1 | 3.3 V supply |
| OLED GND | GND | 6 | Ground |

Use 3.3 V-compatible GPIO wiring. Never apply 5 V directly to a GPIO pin.

## 5. Operating Procedure

AstroEQ Solar Auto Guider is a standalone solar GoTo and autoguiding controller. Once startup checks are complete, the operating sequence is solar GoTo, tracking, manual control, autoguiding, and return HOME. This chapter explains operation using photographs of the LEDs and OLED screens on the original Raspberry Pi Zero 2 W unit.

> **Safety:** Use appropriate solar-observation optics and filters. Monitor the mount's range of motion and cables during GoTo, tracking, and HOME operations, and make sure you can disconnect motor drive power in an emergency. The GoTo and HOME switches are not emergency-stop devices.

### 5.1 Ready LED Lights

After power-on, the Raspberry Pi starts the control program and checks the conditions required for GoTo, including GPS positioning, communications with the AstroEQ mount controller, and solar altitude. Once ready, the **green Ready LED** lights and the OLED displays `PRESS GOTO` / `TO START`. At this stage, the solar telescope should be pointed toward the north celestial pole (NCP), with the mount's counterweight shaft vertically downward in the home position.

![Ready LED on and GoTo standby screen](images/ready.jpeg)

If the Ready LED does not light, check the OLED waiting message. `WAITING FOR GPS` indicates that a GPS fix is pending, `NO GPS FIX` indicates that positioning has not succeeded, and `ASTROEQ` / `NO RESPONSE` indicates that AstroEQ is not responding.

### 5.2 GOTO Button

Place the mount in the specified home position (telescope pointing toward the north celestial pole and counterweight shaft vertically downward), and confirm the surrounding area and cables are safe. With the Ready LED lit, press the **GOTO button** to initiate an automatic slew to the Sun.

The OLED first shows `PLEASE WAIT...` and then `SLEWING` / `TO SUN...` once motion begins.

![Display during solar GoTo](images/slewing.jpeg)

The mount rotates automatically during GoTo. Watch for interference involving the telescope and cables, and monitor the movement.

### 5.3 Tracking LED Lights

When the slew to the Sun is complete and tracking begins, the **blue Tracking LED** lights. The guide camera is then initialized. The OLED shows `STARTING` / `CAMERA...` before switching to the `MOUNT MANUAL` screen.

The Tracking LED indicates that **the mount is tracking**. It does not mean that image-based autoguiding corrections have started. Calibration, described below, is required for autoguiding.

### 5.4 Manual Control Mode

After tracking starts, the OLED displays `MOUNT MANUAL`. On this screen, **short-press** the rotary encoder to select an axis and step size, then **turn the knob** to move the mount by small increments.

![MOUNT MANUAL screen](images/mount_manual.jpeg)

| Selection | Axis | Movement per encoder detent |
|---|---|---:|
| `RA HI` | RA (right ascension) | 180 arcseconds |
| `RA LOW` | RA (right ascension) | 20 arcseconds |
| `DEC HI` | DEC (declination) | 180 arcseconds |
| `DEC LOW` | DEC (declination) | 20 arcseconds |

The initial selection is `RA HI`. `MOVING...` flashes at the top of the display while the mount is moving. **Long-press the encoder (0.8 seconds or longer)** to switch to the autoguiding screen.

### 5.5 Autoguiding Mode

Long-press the rotary encoder on the manual-control screen to open the autoguiding screen. Before calibration, the status reads `AUTO GUIDE: OFF`. Turn the encoder to select an item and short-press to open it.

![Autoguiding menu](images/auto_guide.jpeg)

#### 5.5.1 SET: Camera and Guiding Settings

Select `SET` to adjust the camera settings and autoguiding correction parameters.

![SET menu](images/auto_guide_set.jpeg)

| Item | Function |
|---|---|
| `CAM DEFAULT` | Restore the default camera settings |
| `CAM MANUAL` | Adjust camera settings manually |
| `RA MAX PULSE` | Set the maximum RA correction pulse duration |
| `DEC MAX PULSE` | Set the maximum DEC correction pulse duration |
| `GUIDE PERIOD` | Set the interval between guide corrections |
| `EXIT` | Leave the settings screen |

Opening the settings screen pauses guide corrections. Select `EXIT` to return to the guiding screen.

#### 5.5.2 CENTER: Checking the Solar Center

Select `CENTER` to inspect the solar disc in the guide camera image and the center detected by image processing. `CANNY` indicates high-accuracy center detection using a Canny filter, `OTSU` indicates center detection using Otsu's binary thresholding, and `NO DISK` means the solar disc has not been detected.

![CENTER solar center screen](images/auto_guide_center.jpeg)

Before calibration, confirm that the solar disc fits comfortably inside the image and that the detected center is stable. Short-press to return to the guiding screen.

#### 5.5.3 CALIB: RA and DEC Calibration

Select `CALIB` to display `CAL START` and `BACK`. After checking that the solar image is stable and the mount can move safely, select `CAL START` and short-press to begin calibration.

![CALIB calibration screen](images/auto_guide_calib.jpeg)

During calibration, guide pulses are sent along RA and DEC. The resulting displacement of the solar center is measured to determine **the mapping between camera X/Y axes and mount RA/DEC axes**. Progress displays include `CALIBRATION` / `MEASURING...`, axis and direction with pulse counts such as `RA+ 1` or `DEC- 1`, and measured displacement. Before DEC measurement, a mechanical take-up procedure of up to 24 pulses is performed.

On success, the program returns to the guiding screen. If the startup argument `--enable-guide-after-cal` is supplied as documented, it obtains a guide reference from a stable solar center and then switches to `GUIDE ON`. On failure, `CAL FAILED` is displayed and guide corrections are disabled.

**Important:** Even if `PRESS: BACK` is displayed during calibration, a short press cannot interrupt calibration immediately. Use the independent motor-drive power cutoff if unsafe movement occurs.

### 5.6 HOME Button

To end tracking, first confirm that the return path is safe, then press the **HOME button**. Guiding ends, tracking stops, and, once the stop is confirmed, the mount returns to the position recorded immediately before solar GoTo. The OLED displays `GOTO` / `HOME` / `POSITION` during the return.

![Return to HOME position](images/goto_home.jpeg)

The HOME position is **a reference saved from AstroEQ motor counters**, not an absolute position confirmed by a home sensor. Do not use automatic HOME if lost steps, a power interruption, or manual movement have broken the correspondence between counters and actual mount orientation. After the return, confirm that the mount is stationary. Once it is back at HOME, the Ready LED lights and the controller is again ready for GoTo.

## 6. Raspberry Pi Setup

### 6.1 Tested Software Environment

| Component | Version on the tested stable unit |
|---|---|
| Debian | 13.7 (trixie), ARM64 |
| Linux kernel | `6.18.50+rpt-rpi-v8` |
| Python | 3.13.5 |
| OpenCV | 4.10.0 |
| NumPy | 2.2.4 |
| Pillow | 11.1.0 |
| pySerial | 3.5 |
| GPIO Zero | 2.0.1 |
| python-evdev | 1.9.1 |
| lgpio | 0.2.2.0 |
| luma.oled | 3.16.0 |
| luma.core | 2.4.2 |
| gpsd / Python GPS interface | 3.25 |
| v4l-utils | 1.30.1 |

The table above describes the original Zero 2 W unit, which uses a system-wide apt installation. The one-command installer sets up a Python virtual environment. Package versions may change as the Debian repositories are updated.

| Supported board | Verification status |
|---|---|
| Raspberry Pi Zero 2 W | Hardware verified |
| Raspberry Pi 2 Model B | Rev 1.1 / armhf application and revised installer tested on hardware (upgrade; 0 failures, 0 warnings) |
| Raspberry Pi 3 Model B | Hardware verified on Rev 1.2; updated installer and reboot auto-start verified Dec 22, 2026 (0 failures, 0 warnings at installation) |
| Raspberry Pi 3 Model B Plus | Software support and automated tests passed. Hardware testing pending. |
| Raspberry Pi 4 Model B | Hardware verified on Rev 1.5 |
| Raspberry Pi 5 Model B | Hardware verified on Rev 1.0 |

The Zero 2 W, Pi 4 Model B, and Pi 5 Model B passed initial installation, reinstallation, and hardware operation after reboot. On each of these boards, the SHA-256 of `/boot/firmware/config.txt` matched before and after reinstallation, and no duplicate settings were added.

On December 1, 2026, the installer completed successfully on a Pi 3 Model B Rev 1.2 (`pi3`) running Debian 13.7 Trixie on ARM64 (`aarch64` kernel `6.18.50+rpt-rpi-v8`) with Python 3.13.5. All 16 stable Python source SHA-256 checks passed, and systemd started the service automatically after reboot. The checks detected I2C, the OLED, the rotary encoder, GPS, AstroEQ, and the USB camera. The initial hardware verification reported 0 failures and 2 warnings, one for GPS without a fix and one for the camera's 800×600 at 15 fps mode. The user resolved a power supply issue and subsequently confirmed successful ASAG operation.

### Pi 3 GPIO

On the tested Pi 3 Model B, GPIO Zero 2.0.1 selected `gpiochip0` via `lgpio`. For Pi 2 and both Pi 3 variants, the installer and hardware verifier require the selected header controller to have the label `pinctrl-bcm2835`. If the check fails, use `gpiodetect` to check the controller label and verify that the service account belongs to the `gpio` group.

### Pi 5 GPIO troubleshooting

Use the Raspberry Pi OS Trixie builds of `python3-gpiozero` and `python3-lgpio`. The Raspberry Pi GPIO Zero package `2.0.1-0+rpt1+trixie` includes the gpiochip-number patch. Check the installed versions and their origin with `apt-cache policy python3-gpiozero python3-lgpio`. [Raspberry Pi software sources](https://www.raspberrypi.com/documentation/computers/software-sources.html).

Pi 5 routes the 40-pin header GPIO through its RP1 I/O controller. GPIO Zero uses `lgpio` to select the chip at runtime, and the installer checks its `pinctrl-rp1` label. The device can be `gpiochip0` or `gpiochip4` depending on the kernel. Use `gpiodetect` (from the `gpiod` package) to see the device name and label. Check `ls -l /dev/gpiochip*` and `id USERNAME` for the service account. The installer adds the account to the existing `gpio` group and the hardware verifier opens the selected chip as that account. If the library selects the wrong chip, check the kernel and GPIO packages. The standalone `--test-tracking-led` options use chip 0 and should be omitted if that chip is not RP1.

Run the post-reboot hardware verifier on each assembly. It checks the GPIO backend and chip, I2C/OLED, encoder input device, AstroEQ USB enumeration, gpsd fix, and V4L2. It reports whether `/dev/video0` advertises the stable program's discrete `YUYV` 800×600 at 15 fps mode. Confirm actual frame capture and encoder operation separately.

### 6.2 I2C, USB Host, and Rotary Encoder

All supported boards, including both Pi 3 variants, require the following settings in `/boot/firmware/config.txt`.

```ini
dtparam=i2c_arm=on
dtoverlay=rotary-encoder,pin_a=5,pin_b=6,relative_axis=1,steps-per-period=2
```

Only the Raspberry Pi Zero 2 W additionally requires its micro-USB data port to be placed in host mode:

```ini
dtoverlay=dwc2,dr_mode=host
```

Pi 2 Model B, Pi 3 Model B and B Plus, Pi 4 Model B, and Pi 5 Model B use dedicated USB-A host ports. The installer places a missing `dwc2` line under `[pi02]` on Zero 2 W.

Reboot after changing the boot configuration. The rotary-encoder overlay creates a Linux input device that the program reads through `evdev`.

### 6.3 System Packages

Install the available Debian packages in a terminal on the Raspberry Pi. Use apt package names for apt and PyPI distribution names for pip.

```bash
sudo apt update
sudo apt install python3-opencv python3-numpy python3-pil python3-serial \
  python3-gpiozero python3-evdev python3-lgpio \
  python3-luma.oled python3-luma.core python3-gps \
  gpsd gpsd-clients v4l-utils i2c-tools
```

For Debian 13 (trixie) on ARM64, apt provides `python3-luma.oled` at `3.10.0-1` and `python3-luma.core` at `2.4.2-1`. The tested luma.oled 3.16.0 requires a separate installation. The apt version of luma.core matches the tested 2.4.2 release.

If you need the exact tested versions, run the following as the service user to install the pinned versions into that user's Python environment. Debian 13 marks its Python environment as externally managed. The `--break-system-packages` flag overrides this protection. Even with `--user`, the installed versions can take precedence over the apt versions and affect other Python programs run by the same user. Use this option only if you understand the effects.

```bash
sudo apt install python3-pip
python3 -m pip install --user --break-system-packages 'luma.core==2.4.2' 'luma.oled==3.16.0'
python3 -c "import importlib.metadata as m; print(m.version('luma.core'), m.version('luma.oled'))"
```

To compare your setup with the tested unit, check the OS and apt package versions and the paths from which Python loads the modules. Run the checks as the service's `User`, including after installing pinned versions.

```bash
cat /etc/os-release /etc/debian_version
dpkg --print-architecture
uname -r
/usr/bin/python3 --version
dpkg-query -W python3-opencv python3-numpy python3-pil python3-serial \
  python3-gpiozero python3-evdev python3-lgpio \
  python3-luma.oled python3-luma.core python3-gps gpsd v4l-utils
apt-cache policy python3-luma.oled python3-luma.core
/usr/bin/python3 - <<'PY'
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
for name, dist in (
    ("cv2", "opencv-python"), ("numpy", "numpy"), ("PIL", "Pillow"),
    ("serial", "pyserial"), ("gpiozero", "gpiozero"), ("evdev", "evdev"),
    ("lgpio", "lgpio"), ("gps", "gps"), ("luma.core", "luma.core"),
    ("luma.oled.device", "luma.oled"),
):
    mod = import_module(name)
    value = getattr(mod, "__version__", None)
    if value is None:
        try:
            value = version(dist)
        except PackageNotFoundError:
            value = "dpkg-queryの結果を参照"
    print(f"{name}: {value}  {getattr(mod, '__file__', '')}")
from luma.oled.device import sh1107
PY
```

To reproduce the tested combination, verify that `luma.oled` is `3.16.0`, `luma.core` is `2.4.2`, and `sh1107` imports successfully. If a different version appears, check the user, Python path, and module path shown.

The user running the program needs access to its devices. Common groups are `dialout`, `video`, `input`, `gpio`, and `i2c`. Check device group ownership on the actual system before adding the user to any group.

```bash
sudo usermod -aG dialout,video,input,gpio,i2c USERNAME
```

After changing group memberships, log out and back in or reboot. Before enabling automatic startup, check the OLED at address `0x3C`, V4L2 camera, GPS fix through gpsd, and AstroEQ serial device individually.

### 6.4 Checking Connected Devices (If Needed)

Apply the settings in Section 6.2, reboot, and install the dependencies in Section 6.3 before running these checks. Run them as the service user before starting the integrated program. If `lsusb` is unavailable, install `usbutils` with apt.

**Low-voltage troubleshooting**

On Raspberry Pi OS, run the following command with the peripherals attached.

```bash
vcgencmd get_throttled
```

The expected result under normal conditions is `throttled=0x0`. The first Pi 3 Model B test recorded `0x50005`, indicating current and previously recorded undervoltage and throttling. If you encounter undervoltage, check the power supply and cable against Section 3.1, then reboot and run the check again. See the [Raspberry Pi throttling status flags](https://www.raspberrypi.com/documentation/computers/os.html#get_throttled).

**OLED**

```bash
i2cdetect -l
i2cdetect -y 1
```

Verify that I2C bus 1 exists and that the scan shows `3c`. An entry of `UU` means a kernel driver is using the address. If `3c` is missing, check the bus number, OLED power, GND, SDA, SCL, and address. If you get a permission error, check the group that owns `/dev/i2c-1` and the user running the check.

**Rotary encoder**

```bash
/usr/bin/python3 - <<'PY'
from evdev import InputDevice, list_devices
for path in list_devices():
    device = InputDevice(path)
    try:
        print(path, device.name)
    finally:
        device.close()
PY
```

Verify that the service user can see exactly 1 device named `rotary@5`. If it is missing, check the overlay in Section 6.2 and the permissions on `/dev/input/event*`. The push switch uses the separate BCM13 input.

**GPS and AstroEQ**

```bash
lsusb
systemctl status --no-pager gpsd.socket
gpspipe -w -n 20
/usr/bin/python3 -m serial.tools.list_ports -v
```

Check `lsusb` for GPS ID `1546:01a7` and the AstroEQ VID:PID listed in Chapter 3. In `gpspipe`, confirm that `DEVICES` lists the receiver path and that `TPV` provides a valid fix with UTC, latitude, and longitude. If the receiver appears in the USB listing but is missing from `DEVICES`, check its registration with `gpsd` and inspect `journalctl -u gpsd.service -b --no-pager`.

Match the AstroEQ VID:PID to its device name in the serial port list. Verify that the user has read and write access and that no other process is using the port. Check the AstroEQ response during integrated startup as described in Chapter 7.

**USB guide camera**

```bash
v4l2-ctl --list-devices
v4l2-ctl -d /dev/video0 --all
v4l2-ctl -d /dev/video0 --list-formats-ext
```

The default device for integrated startup is `/dev/video0`. Verify that this node captures video from the intended camera and check the formats it supports. The stable release requests `YUYV`, 800×600, and 15 fps. The actual format depends on the device and driver. Frame capture is checked during camera initialization after tracking starts.

## 7. Installing the Python Scripts

### 7.1 One-Command Installer

Use the same installer on all listed boards. Pi 2 is identified as pi2 and requires Debian 13 (Trixie), armhf/armv7l. Pi 3 (pi3) and the other boards require arm64/aarch64.

```bash
git clone https://github.com/jun1wata/AstroEQ-Solar-Auto-Guider.git
cd AstroEQ-Solar-Auto-Guider
sudo bash install.sh
```

The installer checks the hardware, OS, apt repositories, disk space, existing services, and model-specific boot configuration before making changes. It installs the Debian packages listed in Section 6.3 and uses an isolated Python environment for the tested `luma.core 2.4.2` and `luma.oled 3.16.0` versions. It does not use `--break-system-packages`, start the service, open the AstroEQ serial port, or send motor commands. It backs up `/boot/firmware/config.txt`, adds only missing non-conflicting settings, installs the 19 stable source files under `/opt/astroeq-solar-auto-guider/src`, and enables the service for the next boot. The installer runs the AZ-GTi firmware identification and direction regression tests using simulated serial replies before replacing the application source; it does not connect to the mount.

For an existing installation, return the mount to HOME and confirm it is stopped before stopping the service. In the existing repository, run:

```bash
sudo systemctl stop astroeq-solar-auto-guider.service
git pull --ff-only
sudo bash install.sh
```

If a custom systemd override (for example, a previous experimental release) changes the launch command, the installer stops before making changes. Review and back up that override, restore the standard launch configuration, and run `sudo systemctl daemon-reload` before retrying. Do not remove unrelated settings.

At the final prompt, reboot when you are ready. In a non-interactive installation, reboot occurs only when explicitly requested.

```bash
sudo bash install.sh --reboot
```

After reboot, run the read-only installation and hardware checks. Device checks report missing GPS, AstroEQ, camera, or OLED hardware without issuing AstroEQ commands.

```bash
sudo bash /opt/astroeq-solar-auto-guider/scripts/verify_install.sh --post-reboot --hardware
```

On Pi 2 and Pi 3, check for a passing GPIO result with `pinctrl-bcm2835`, access to `/dev/i2c-1`, and detection of the OLED at `0x3c` and encoder as `rotary@5`. Review any GPS fix or camera mode warnings using Section 6.4.

To uninstall, first use the normal shutdown procedure in Chapter 12 and verify that the mount is stationary. The uninstaller refuses to stop an active service unless `--stop-active` is explicitly supplied. Managed files and runtime data are moved to `/var/backups/astroeq-solar-auto-guider` rather than deleted, and shared Debian packages are kept.

```bash
sudo bash /opt/astroeq-solar-auto-guider/scripts/uninstall.sh --stop-active
```

### 7.2 Manual Installation

Place the repository in the installation directory of your choice. The example uses `/home/pi/AstroEQ-Solar-Auto-Guider`. Substitute your actual user name and path.

```bash
git clone https://github.com/jun1wata/AstroEQ-Solar-Auto-Guider.git /home/pi/AstroEQ-Solar-Auto-Guider
```

The `src` directory contains the 16 unchanged stable Python source files.

| Role | Files |
|---|---|
| Integrated launcher | `run_solar_goto_with_oled.py` |
| Solar position, GoTo, and tracking | `astroeq_sun_position.py`, `astroeq_sun_tracking_generic_ch340.py`, `astroeq_sun_tracking_guided.py`, `astroeq_tracking_relative_goto_1arcsec.py` |
| Mount and guiding interfaces | `astroeq_remote_mount.py`, `astroeq_guide_socket.py`, `astroeq_pulse_autoguide.py`, `astroeq_guide_quality.py` |
| Camera calibration | `astroeq_camera_calibration_halfarcsec.py` |
| Startup and OLED controls | `astroeq_startup_oled.py`, `oled_ui_dev.py`, `oled_ui_camera_calibration_1arcsec_dev.py`, `solar_center_oled_modes_right.py`, `ssd1315_encoder.py`, `ssd1315_oled_modes_right.py` |

Run the integrated launcher from the `src` directory.

```bash
cd /home/pi/AstroEQ-Solar-Auto-Guider/src
python3 -u run_solar_goto_with_oled.py \
  --ra-west-dir 0 \
  --dec-south-dir 1 \
  --enable-guide-after-cal \
  --cal-drift off
```

The direction arguments depend on the mount. Check both axes under safe conditions before unattended operation. Verify any values taken from another mount before using them.

Run the first manual launch as the account specified in the service's `User` field, before enabling the service in Chapter 8. If the service is already in use, follow the normal shutdown procedure in Chapter 12 and stop the service before launching manually. Keep the old `astroeq-sun.service` and any other AstroEQ control software stopped during the manual launch.

Start with the stationary checks in Chapter 12. Check the terminal log and the OLED indication for the reason the unit is waiting. To end the manual run, confirm that the mount has stopped, then press `Ctrl+C`.

## 8. Automatic Startup at Power-On

A single systemd service can launch the integrated program. The tested configuration uses `Restart=no` and has no `ExecStartPre` wait for USB devices.

```ini
[Unit]
Description=AstroEQ Solar Auto Guider
Wants=gpsd.socket
After=gpsd.socket systemd-udev-trigger.service
[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/AstroEQ-Solar-Auto-Guider/src
ExecStart=/usr/bin/python3 -u /home/pi/AstroEQ-Solar-Auto-Guider/src/run_solar_goto_with_oled.py --ra-west-dir 0 --dec-south-dir 1 --enable-guide-after-cal --cal-drift off
Restart=no
[Install]
WantedBy=multi-user.target
```

Substitute the actual user name and paths in `User`, `WorkingDirectory`, and `ExecStart`, then use the following command to place the service file.

```bash
sudoedit /etc/systemd/system/astroeq-solar-auto-guider.service
```

After saving the service definition, reload systemd, enable the service, and start it.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now astroeq-solar-auto-guider.service
```

Check the service status and logs for the current boot.

```bash
systemctl status --no-pager astroeq-solar-auto-guider.service
journalctl -u astroeq-solar-auto-guider.service -b --no-pager
```

An `active` service may still be waiting for a GPS fix or checking devices. Compare the OLED message with the logs above. If the service shows `failed` or exits immediately, look for the first error in the log.

- For `ModuleNotFoundError` or an OLED import error, follow Section 6.3 using the service's `User` and `/usr/bin/python3`.
- For path or permission errors, check `WorkingDirectory`, the script path in `ExecStart`, and the group ownership of the relevant devices.
- If GPS is still waiting, AstroEQ fails to respond, or the camera fails to appear or start, return to the checks in Section 6.4. Stop the mount safely before inspecting the USB connections.

With `Restart=no`, the service stays stopped after an abnormal exit. Resolve the cause and verify that the mount is stopped and safely positioned before starting it again. If you changed the unit definition, run `sudo systemctl daemon-reload` before starting.

```bash
sudo systemctl start astroeq-solar-auto-guider.service
```

## 9. Controlling the AstroEQ Equatorial Mount Controller

### 9.1 Direct USB Serial Control

The Raspberry Pi acts as the direct host for AstroEQ, with no PC or ASCOM, INDI, or PHD2 process required. The launcher detects supported USB IDs, opens the AstroEQ serial connection at 9600 bit/s, checks the response, and reads the motor parameters needed for GoTo and guiding.

The integrated configuration assigns a single owner to the physical serial connection. Camera calibration and autoguiding request mount moves through the local guiding interface, keeping the serial connection free of competing sessions.

### 9.2 Solar Center Detection

The software reads the guide camera as a V4L2 device. Image processing detects the solar limb and calculates the disc's center and radius. Calibration requires a stable center from a short sequence of frames. Missing or excessively scattered center detections cause calibration to fail before those detections can produce a mount move.

The OLED camera view offers the `CANNY`, `OTSU`, and `NONE` display modes. These modes affect the view and leave the meaning of the measured data from the 110-minute test unchanged.

### 9.3 RA and DEC Calibration

Calibration measures the image displacement produced by guide-rate pulses and builds a matrix that maps camera X and Y to mount RA and DEC. The documented service arguments use `--cal-drift off` to disable drift measurement and `--enable-guide-after-cal` to allow autoguiding after successful calibration.

The stable release calibrates in this order.

1. Obtain a stable solar center.
2. Send positive RA pulses until the target displacement is reached, within the implemented pulse limit.
3. Return RA using the same number of pulses in the opposite direction.
4. Take up mechanical play in DEC as described in the next section.
5. Measure using positive DEC pulses, then return using the same number of pulses in the opposite direction.
6. Validate the 2 calibration vectors and enable the guiding transform.

The stable algorithm uses 95% of the available guide rate and 1000 ms calibration pulses. The target displacement is 180 arcseconds, and the forward measurement is limited to 60 pulses on each axis. These values are the calibration settings in the stable source. They do not represent measured guiding performance.

### 9.4 DEC Mechanical Take-Up (Maximum 24 Pulses)

Before DEC calibration, the stable source sends DEC pulses in one direction and checks how far the solar center moves between consecutive images. It requires consistent detected motion and stops after a maximum of 24 pulses. Calibration fails if effective take-up cannot be confirmed within that limit.

This procedure removes mechanical play before measuring the DEC calibration vector.

### 9.5 RA and DEC Autoguiding by Rate × Time

After calibration, the software records a fixed guiding reference from stable solar-center samples. For each correction, it converts the X and Y center error using the calibration matrix, selects 1 axis per correction cycle, and drives that axis at the AstroEQ guide rate for the calculated duration. The configured per-axis maximum limits the pulse duration.

In the OLED's `SET` menu, you can change the maximum RA pulse, maximum DEC pulse, and guide period. The guiding UI uses its `--guide-gain` startup argument to calculate the pulse correction. The integrated launcher omits this argument, so the guiding UI uses its default of 0.2. Stable UI defaults include a maximum pulse duration of 500 ms and a guide period of 5 seconds. The software does not generate arbitrary corrections during a brief loss of solar-disc detection and stops guiding if the loss persists.

### 9.6 OLED and Rotary Encoder Operation

#### From Startup to Manual Control

When the integrated program starts after power-on, the OLED displays the title `AstroEQ`, `Solar`, `Auto`, `Guider`, followed by the status of the device checks. The messages are `WAITING FOR GPS` while waiting for GPS, `NO GPS FIX` when there is no fix, and `ASTROEQ` / `NO RESPONSE` if AstroEQ fails to respond.

When the green Ready LED lights, the OLED shows `PRESS GOTO` / `TO START`. Complete the checks in Chapter 12 before pressing GoTo. The display shows `PLEASE WAIT...` after accepting the request and `SLEWING` / `TO SUN...` when the mount starts slewing. When tracking starts, the blue Tracking LED lights. The OLED shows `STARTING` / `CAMERA...` during camera initialization, then switches to `MOUNT MANUAL`.

On the manual screen, short presses cycle through `RA HI` → `RA LOW` → `DEC HI` → `DEC LOW`. The initial selection is `RA HI`. Turn the knob to request relative motion on the selected axis. For 1 detent, the request is 180 arcseconds in HI and 20 arcseconds in LOW. `MOVING...` flashes at the top of the screen while a move is in progress.

The switch classifies the press at release. A press under 0.8 seconds counts as short, and a press of 0.8 seconds or more counts as long. Long-press on the manual screen to open the guiding screen, which shows `AUTO GUIDE: OFF` before calibration.

#### Guiding Screen and Calibration

Turn the knob to select an item and short-press to open it.

| Item | Operation |
|---|---|
| `SET` | Camera and guiding settings. The items are `CAM DEFAULT`, `CAM MANUAL`, `RA MAX PULSE`, `DEC MAX PULSE`, `GUIDE PERIOD`, and `EXIT`. Opening settings pauses guide corrections. A short press on `EXIT` returns to the guiding screen while keeping corrections paused. |
| `CENTER` | Inspect the solar image and detected center. Short-press to return to the guiding screen. |
| `CALIB` | Displays `CAL START` and `BACK`. Turn the knob to select `CAL START`, then short-press to start calibration on the mount. |

At the start, `MEASURING...` appears below `CALIBRATION`. During measurement, the OLED shows the axis, direction, and pulse count, such as `RA+ 1` or `DEC- 1`, followed by measured and target displacement in arcseconds. `PRESS: BACK` also appears while calibration is running. Calibration runs synchronously, so pressing the switch cannot interrupt it immediately. If there is a hazard, cut drive power as described in Chapter 12.

On success, the program returns to the guiding screen. With the documented startup arguments, it acquires a new reference from a stable solar center while displaying `CAL OK / GUIDE OFF`. The status changes to `GUIDE ON` when guiding is enabled.

On failure, the display shows `CAL FAILED` and `PRESS: BACK`, and guide corrections are disabled. Short-press to return to `CAL START` / `BACK`. Moves already performed are left in place. Check the solar image, mount position, cable clearance, and reason in the log before retrying. DEC take-up follows the procedure in Section 9.4, with a maximum of 24 pulses.

#### Pausing Guide Corrections and Returning HOME

Long-press on the guiding screen to switch to `MOUNT MANUAL` and pause automatic corrections. Solar tracking continues. If a valid calibration remains, returning to the guiding screen with the documented startup arguments acquires a fresh reference and resumes corrections.

To end tracking as well, confirm that the return path is safe, then press the dedicated HOME switch while tracking. The guiding UI closes and the mount returns to the position saved immediately before GoTo once the program confirms both axes have stopped. During the return, the OLED shows `GOTO` / `HOME` / `POSITION`. Afterward the program checks the standby conditions again and returns to `PRESS GOTO` / `TO START` once they pass.

### 9.7 Sky-Watcher Equatorial Mount Support

The software supports the Sky-Watcher motor control protocol and directly controls the mount from a Raspberry Pi via an EQ Direct cable. On connection, it retrieves the mount model name, firmware version, and the number of steps per revolution of the RA and DEC axes.

The following Sky-Watcher equatorial mounts can be identified by their model and are intended targets for solar GoTo and autoguiding support.

- AZ-GTi (equatorial mode)
- EQ3 GOTO / GOTO-W
- EQ5 GOTO / GOTO-W
- AZ-EQ5 GT
- Star Adventurer GTi
- EQ6 Pro SynScan / NEQ6 Pro SynScan
- EQ6-R Pro
- AZ-EQ6 Pro
- CQ350 Pro

Solar GoTo and autoguiding have been verified on the AZ-GTi using actual hardware. The other models are compatibility candidates based on the communication protocol and have not been hardware-tested.

#### AZ-GTi firmware identification (2026-12-30)

In equatorial use, the standard firmware and the Right Arm AZ/EQ Dual Mode firmware require different DEC direction mappings. ASAG reads the AZ/EQ capability bit (0x08) using the read-only Extended Inquire Status EX command on both axes (`:q1010000` and `:q2010000`). It selects the DEC mapping automatically; RA is unchanged. The firmware version alone is not sufficient to distinguish the two variants. If either response is unavailable, invalid or inconsistent, motion is blocked. This is a firmware capability check, not detection of the current SynScan operating mode: the mount must still be physically configured for equatorial operation and placed at HOME.

The V3.40 Right Arm AZ/EQ Dual Mode firmware was verified on Raspberry Pi 3 and Pi 4 on 2026-12-30. The previous V3.36 standard firmware was used successfully with the earlier ASAG release. Standard V3.26/V3.40 and both V3.54 variants (including the newer MC029 board) are covered by simulated protocol tests, not new hardware verification. The standard firmware must respond to the capability inquiry for motion to be permitted. Other mount mappings are unchanged.

Predictive periodic error correction (PEC) for Sky-Watcher mounts is planned for a future release. The current version performs conventional autoguiding corrections.

## 10. Solar GoTo Calculations

### 10.1 Solar Position

The program obtains UTC and the observing location from GPS and converts UTC to Julian date. It computes the Sun's right ascension and declination using the USNO approximation and obtains its hour angle from local sidereal time.

### 10.2 Angular Motion from Home

The mechanical coordinate transform from solar hour angle and declination to RA and DEC motion follows the AstroEQ Solar GoTo implementation tested on the mount. The configured RA-west and DEC-south direction arguments then determine the sign for each axis.

The expected home position has the telescope pointing toward the north celestial pole with the counterweight shaft vertically downward. Image calibration cannot substitute for this mechanical starting position.

### 10.3 Conversion to Motor Counts

The program converts angles to movement counts using the RA and DEC counts per revolution read from AstroEQ. GoTo uses the controller's 24-bit counters and rejects any movement that the program's signed-difference calculation cannot represent unambiguously.

### 10.4 Home Position Management

Immediately before Solar GoTo, the program records the RA and DEC counters as the return reference. HOME stops tracking and requests a return to that reference. The return position can become invalid if missed steps, manual motion, or power loss breaks the correspondence between the counters and the actual mount position.

## 11. Coarse Polar Alignment Using Solar GoTo

Solar GoTo can help with coarse polar alignment. Start from the specified home position, run Solar GoTo, and use the mount's altitude and azimuth adjustments to center the safely filtered solar image.

This method provides coarse alignment only. A single solar position cannot independently eliminate both altitude and azimuth errors. Image drift correction by the autoguider does not establish the accuracy of the polar alignment.

## 12. Safety

Use only equipment designed for solar observation. Never view the Sun through an unfiltered optical system, finder, or camera. Use a suitable solar filter or dedicated solar telescope. Inspect the filters, mount, cables, and stops before applying power.

The software provides no independent collision detection. Before the first GoTo, check the home position, motor directions, cable clearance, travel range, balance, and that the mount has stopped. Keep clear of moving parts.

GoTo, HOME, and the encoder switch send inputs to the software. Reliable emergency stopping requires an independent means of stopping the mount safely, such as immediately cutting motor power. A software or serial communications failure can prevent a stop command from reaching AstroEQ.

### 12.1 Optical and Mechanical Checks

Inspect the main telescope, guide scope, and finder separately. For optics that use a front-aperture filter, securely fit a solar filter specified by the manufacturer for that purpose. Check for scratches, tears, loose edges, and anything that could cause it to come off. Use dedicated solar telescopes with the optical configuration and procedures specified by the manufacturer. Remove any unused finder or securely block its front aperture.

Before starting GoTo, set the mount to the mechanical home position in Section 10.2. Point the telescope tube toward the north celestial pole, with the counterweight shaft vertically downward. Verify that the tripod, tube, and counterweights are secure and that the mount is balanced. Route the power, USB, and camera cables with enough slack to avoid wrapping around the axes, pinching, or tension throughout GoTo, tracking, and HOME travel.

### 12.2 First-Test Sequence

1. Perform the first stationary checks and drive-direction test with the main telescope, guide scope, and finder protected from hazardous sunlight. Check the devices in Section 6.4 with the mount stationary. On first startup, check the OLED and logs without pressing GoTo. Conditions such as solar altitude can keep the unit in standby.
2. Perform the initial drive-direction check while pointing safely away from the Sun. Follow the mount manufacturer's test procedure. Away from the travel limits, move each axis briefly, one at a time, and verify the RA-west and DEC-south directions. If you are unsure about direction or stopping, check the settings and wiring before proceeding to Solar GoTo.
3. Configure the optics for solar observation and return the mount to mechanical home. Before GoTo, verify that the mount is stopped and check the travel path, cable clearance, and independent means of cutting drive power. Monitor the motion and keep the power cutoff within immediate reach when starting GoTo.
4. Before calibration, inspect the solar disc and detected center in `CENTER`. Make sure the disc is fully in frame, the center is stable, and there is enough mechanical clearance and room in the image for test moves on both RA and DEC. Then select `CAL START`. Continue to monitor mount motion and the cables after guide corrections start.

### 12.3 Fault Detection and Normal Shutdown

The stable release stops automatic corrections if solar-disc detection is lost for more than 3 seconds while guiding or if the image error exceeds the default 35 px threshold when it evaluates a correction. If the image error fails to improve after 3 consecutive corrections, the software logs a warning and continues correcting. Check the mount immediately if you hear unusual noises or notice incorrect movement, cables pulling tight, or the target leaving the field of view.

To stop only automatic corrections, switch from the guiding screen to the manual screen as described in Section 9.6. Solar tracking continues. For normal shutdown, check that the return path is safe and press HOME while tracking. HOME first stops tracking. It moves toward the recorded position only after confirming that the mount has stopped. Verify that the return is complete and the mount is physically stationary.

If manual movement of an axis, missed steps, or power loss makes the saved position unreliable, avoid automatic HOME and restore the mount position using the equipment's procedure.

### 12.4 Cutting Drive Power in an Emergency

Before operation, identify an external power switch or independent cutoff that can immediately remove power from the motors in accordance with the AstroEQ and mount specifications. If there is a risk of collision or entanglement, unexpected motion, or uncertainty that the mount has stopped, use the designated cutoff without waiting for software operations to finish.

Unplugging USB, switching off the Pi, pressing `Ctrl+C`, or stopping the service does not verify that drive power is off or that the mount is stationary. If a communications failure or abnormal exit prevents you from confirming that the stop command reached the mount, cut drive power and verify that motion has stopped. Resolve the cause and check the cables and mount position before restoring power and restarting from mechanical home.

## 13. Current Limitations and Future Work

### 13.1 Scope of the Public Stable Release

| Feature | Status in the public stable release |
|---|---|
| GPS position and UTC acquisition | Included |
| Solar GoTo and direct AstroEQ control | Included |
| Solar center detection | Included |
| Image-based RA and DEC calibration | Included |
| DEC take-up during calibration (maximum 24 pulses) | Included |
| RA and DEC autoguiding by rate × time | Included |
| OLED and rotary encoder controls | Included |

This test alone does not establish compatibility with other GPS receivers, cameras, mount mechanisms, or AstroEQ configurations. The system has no absolute home sensor or automatic mechanical collision detection.

### 13.2 Field Test Setup

This photograph shows the test configuration. It includes the equatorial mount, the main telescope used for solar H-alpha imaging, the solar guide scope mounted above it, and the AstroEQ Solar Auto Guider at the lower left.

![AstroEQ Solar Auto Guider field test setup](images/astroeq_solar_autoguider_test.jpg)

### 13.3 110-Minute Solar Autoguiding Field Test

This is a recorded field test of standalone solar autoguiding with a Raspberry Pi Zero 2W and AstroEQ Solar Auto Guider.

The main telescope and the solar guide scope were installed on the same equatorial mount. AstroEQ Solar Auto Guider calculated the solar center from guide-scope images and controlled RA and DEC using guide rate × pulse duration. Changes in the solar center position were also measured independently from SER images recorded by the main telescope.

The figure shows X and Y movement in arcseconds over approximately 110 minutes. The upper plot shows position offsets from the mean, calculated from the main telescope's SER images. The lower plot shows signed offsets calculated from the solar guide-scope images used by AstroEQ Solar Auto Guider. Blue represents X and orange represents Y in both plots. The stacked plots compare the 2 optical paths during the same autoguiding test.

![Measured results of the 110-minute solar autoguiding test, with main telescope above and guide scope below](images/solar_guiding_110min.png)

The figure shows the measured data as originally plotted. It reports no uncalculated RMS values, maximum errors, correction rates, or comparisons with unguided performance. The test covered the stable rate × time autoguiding implementation. Backlash measurement and automatic compensation were outside its scope.

## 14. License

The project's original Python source code is released under the MIT License with the existing copyright notice.

```text
Copyright (c) 2026 Junichi Watanabe
```

[LICENSE](LICENSE) contains the copyright and permission notices. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for official third-party license sources and how each component is used.

### Third-Party Software and Reference Projects

| Project or library | License or notice | Relationship to this project |
|---|---|---|
| AstroEQ — Thomas Carpenter | AstroEQ `License.txt` grants MIT-style permission with additional project-specific terms requiring open-source publication of changes, prohibiting use for commercial gain, and requiring a link to the original project. | This project uses the serial communications protocol. AstroEQ firmware and official software are excluded. |
| PHD2 / OpenPHDGuiding | BSD 3-Clause | The separate development effort references the PHD2 approach. PHD2 source is excluded. |
| OpenCV | Apache License 2.0 | Runtime dependency |
| NumPy | BSD 3-Clause | Runtime dependency |
| Pillow | MIT-CMU (derived from PIL) | Runtime dependency |
| pySerial | BSD 3-Clause | Runtime dependency |
| GPIO Zero | BSD 3-Clause | Runtime dependency |
| python-evdev | BSD 3-Clause | Runtime dependency |
| luma.oled / luma.core | MIT | Runtime dependencies |
| lgpio | Unlicense | Runtime dependency |
| gpsd / Python GPS interface | gpsd project licensing. The main components are BSD-2-Clause. | Runtime and service dependency |

Each third-party component remains under its own license. The project's MIT License leaves those terms in effect. Review and comply with AstroEQ's additional terms when redistributing or modifying AstroEQ materials. This project is unofficial and unaffiliated with AstroEQ and PHD2/OpenPHDGuiding.

## 15. References

| Reference | URL |
|---|---|
| AstroEQ | https://github.com/TCWORLD/AstroEQ |
| AstroEQ License | https://github.com/TCWORLD/AstroEQ/blob/master/License.txt |
| PHD2 / OpenPHDGuiding | https://github.com/OpenPHDGuiding/phd2 |
| PHD2 License | https://github.com/OpenPHDGuiding/phd2/blob/master/LICENSE.txt |
| USNO: Computing Approximate Solar Coordinates | https://aa.usno.navy.mil/faq/sun_approx |
| USNO: Computing Approximate Sidereal Time | https://aa.usno.navy.mil/faq/GAST |
| Raspberry Pi Documentation | https://www.raspberrypi.com/documentation/ |
| OpenCV Documentation | https://docs.opencv.org/ |

---

This repository publishes the 16 stable Python source files from the Raspberry Pi Zero 2W unit with the calibration algorithm, AstroEQ communications method, and DEC take-up procedure of up to 24 pulses unchanged.
