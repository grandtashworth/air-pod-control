# Air Pod Control

AirPods on Linux, from the notification area. Click the icon, follow the
picture, and this computer's sound plays through your AirPods.

<p align="center"><img src="docs/demo.gif" width="408" alt="The window showing how to pair AirPods, then connecting and playing sound through them"></p>

- **Shows you what to do.** The window acts out each step, and notices when your
  AirPods are ready.
- **Moves the sound for you.** Everything playing follows to the AirPods when
  they connect, and goes back to where it was when they leave.
- **Carries on by itself.** Once paired, take them out of the case and they can
  connect without a click.
- **Battery and noise control.** Left, right and case levels, and noise
  cancellation, transparency or adaptive on the models that have them.

## Install

Download the package from the [latest release](https://github.com/grandtashworth/air-pod-control/releases/latest), then:

```sh
sudo apt install ./air-pod-control_*_all.deb        # Debian 12+, Ubuntu 24.04+
sudo dnf install ./air-pod-control-*.noarch.rpm     # Fedora
```

Open **Air Pod Control** from the applications menu. After that the icon is
there each time you log in.

On GNOME the icon needs the
[AppIndicator extension](https://extensions.gnome.org/extension/615/appindicator-support/).
Without it, open the window from the applications menu.

## Connecting

1. Put both AirPods in the case and open the lid.
2. Make the light flash white:
   - AirPods Pro 3 and AirPods 4: double-tap the front of the case.
   - Earlier models: hold the button on the back of the case.
3. Click **Connect**.

They stay paired with your phone too. Whichever device connects last has them.

## If something is wrong

The window says what happened and what to try. More detail:

```sh
air-pod-control --status                      # what the service knows
journalctl --user -u air-pod-control          # what it has been doing
```

**The sound breaks up.** Click the bars at the top left of the window, or
**Connection** in the icon's menu. It says whether the signal, this computer or
the sound mode is to blame, and lets you choose a steadier mode or reconnect.

**Telephone quality, or no sound, because of BlueALSA.** BlueALSA is an older
audio service that can take the music channel before PipeWire or PulseAudio
sees it. The window notices and offers to turn it off, after asking for your
password. Anything you set up to use BlueALSA stops too. To have it back:
`sudo systemctl enable --now bluealsa`.

**Pairing fails every time.** Some Bluetooth adapters pair with AirPods only in
classic mode. Set `ControllerMode = bredr` under `[General]` in
`/etc/bluetooth/main.conf` and restart `bluetooth`. Low Energy devices, such as
some mice, stop working while it is set.

**Calls.** The microphone uses Bluetooth's telephone mode, which lowers sound
quality while it is on. Air Pod Control chooses the good-quality mode when it
connects and leaves your microphone as it was.

## How it works

| | |
|---|---|
| `air-pod-control --daemon` | A user service. Talks to BlueZ over D-Bus, routes sound with `pactl`, and asks the AirPods for battery and noise control. D-Bus starts it when needed. |
| `air-pod-control` | The icon and the window. Draws what the service reports. |

Nothing runs as root and nothing goes over the network. On X11 the window blurs
a picture of what is behind it, which is kept in memory only while it is open.

## Develop

```sh
/usr/bin/python3 -m airpodcontrol --daemon    # in one terminal
/usr/bin/python3 -m airpodcontrol             # in another
tests/container.sh unit                       # tests, in a Debian container
tests/container.sh flow                       # the daemon with a real PipeWire
tests/container.sh tests/window.sh            # real clicks on a virtual display
packaging/build.sh                            # .deb and .rpm into dist/
```

**To release**, change `__version__` in `airpodcontrol/__init__.py` and push to
`main`. When every test passes, the pipeline tags that version and publishes
both packages.

## Credits

The battery and noise control messages were worked out by the
[LibrePods](https://github.com/librepods-org/librepods) project and
[AAP-Protocol-Definition](https://github.com/tyalie/AAP-Protocol-Definition).
This is a separate program that shares no code with them.

GPL-3.0. Not made by, or connected with, Apple Inc. AirPods is a trademark of
Apple Inc. The artwork is original and drawn in code.
