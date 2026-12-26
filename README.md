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
- **Microphone too.** Calls use the AirPods while they are connected, and your own
  microphone again when they leave. Test it with a live meter.
- **Pauses when you take one out**, and carries on when you put it back. The icon
  shows which one is out. Turn pausing off in the icon's menu if you share them.
- **Notices your case opening.** The icon becomes a case with its lid lifting; click
  it to connect. It knows your case from other people's.
- **Battery and noise control.** Left, right and case levels, and noise
  cancellation, transparency or adaptive on the models that have them.
- **Warns you in time.** The icon shows a battery at 20%, red at 10%, with one
  notification for each.
- **Finds where sound gets lost.** The connection page follows it from the player,
  through the computer, to the radio, and says which one is dropping it.
- **Tells you why it crackles.** Weak signal, busy computer or wrong sound mode
  all sound alike. It knows which, and offers the fix.

Tried so far with AirPods Pro 3. Other models should work, and
[reports](https://github.com/grandtashworth/air-pod-control/issues/new/choose)
are welcome.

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

## Troubleshooting

### It crackles, or sounds like a telephone

This is the one to check first. It feels like a bad Bluetooth connection and
usually isn't.

1. Click the bars at the top left of the window, or **Connection** in the icon's
   menu.
2. If it says **telephone mode**, click **Get full quality**, then **Turn off
   BlueALSA**, and enter your password.
3. The AirPods reconnect by themselves in a few seconds, in music mode.

<p align="center"><img src="docs/full-quality.png" width="750" alt="The Connection page saying the sound is in telephone mode, then the offer to turn off BlueALSA, then the same page in music mode"></p>

BlueALSA is an older audio service, often installed as `bluez-alsa-utils`. It can
take the AirPods' music channel before PipeWire or PulseAudio sees it. That
leaves the telephone channel, which is mono and turns every small loss into a
crackle, or no sound at all. Anything you set up to use BlueALSA stops when you
turn it off. To have it back:

```sh
sudo systemctl enable --now bluealsa bluealsa-aplay
```

If the page says something else is to blame:

| It says | Try |
|---|---|
| The signal is weak or fair | Move closer, or choose **Steady** |
| This computer is too busy | Close something heavy |
| All good, but it still breaks up | **Reconnect**, then **Steady** |

### It breaks up, and you want to know why

Play something and open **Connection**. It checks the last minute at every step:

| | A warning here means |
|---|---|
| **Player** | Sound already had gaps when it arrived: the website, network or player |
| **Computer** | The computer was too busy to handle it in time |
| **Radio** | More was waiting to be sent than fits, so some was thrown away |
| **AirPods** | Never shown. They don't report what they receive, so suspect them only when the rest is green |

The sound is examined in memory while that page is open, and never stored or sent.
On Ubuntu the radio step can only show signal strength.

### Short gaps, every few seconds

Where there is a lot of Wi-Fi, sound has to wait for its turn on the air. PipeWire
lets very little of it wait and throws the rest away, which you hear as gaps. Air Pod
Control gives it more room each time sound starts. Ubuntu does not let one program
help another in this way (`kernel.yama.ptrace_scope` is 1), so there it cannot. On
every system it helps to be nearer the computer and to have its aerials attached.

### It stutters when the computer is busy

Sound should go ahead of other programs. If your sound system starts before you log
in, Linux refuses it that priority and it never asks again. Air Pod Control asks
again each time your AirPods connect. To check, run
`ps -eLo cls,rtprio,comm | grep data-loop`: `RR` or `FF` is right, `TS` is not. If it
stays `TS`, make sure the `rtkit` package is installed.

### The case shows no battery level

The case can only report through an AirPod that is inside it. Put one in with
the lid open. After that its last level stays, dimmed.

### They disconnect when I shut the case

AirPods hang up when the empty case shuts. Air Pod Control calls them back within
a few seconds, up to a minute and a half after they connect. Later than that it
leaves them, since a phone may have taken them: click **Connect**.

### Pairing fails every time

Some Bluetooth adapters pair with AirPods only in
classic mode. Set `ControllerMode = bredr` under `[General]` in
`/etc/bluetooth/main.conf` and restart `bluetooth`. Low Energy devices, such as
some mice, stop working while it is set.

### Calls sound worse than music

Bluetooth cannot carry full-quality music and a microphone at the same time.
While a program listens, both go through a narrower voice channel; when it stops,
music quality comes back by itself. The window names the program that is
listening. To keep music at full quality throughout, click the microphone at the
top of the window and choose another one.

On PipeWire with WirePlumber 0.5 or later (Debian 13, Ubuntu 26.04, Fedora) this
switching is automatic, and the AirPods become your microphone when they connect.
On older systems and PulseAudio, choose **AirPods** on that page when you want
them, and the voice channel stays on until you choose the other one.

### Nobody can hear me

Click the microphone at the top of the window, then **Test it**, and speak. If
the bars turn green the microphone works, and the program you are using is
listening to a different one: choose the default microphone in its settings.

### Something else

The window says what happened and what to try. For more detail:

```sh
air-pod-control --status                      # what the service knows
journalctl --user -u air-pod-control          # what it has been doing
```

Then [tell us about it](https://github.com/grandtashworth/air-pod-control/issues/new/choose).
`--status` leaves out your AirPods' name and address; the journal does not.

## How it works

| | |
|---|---|
| `air-pod-control --daemon` | A user service. Talks to BlueZ over D-Bus, routes sound with `pactl`, and asks the AirPods for battery and noise control. D-Bus starts it when needed. |
| `air-pod-control` | The icon and the window. Draws what the service reports. |

Nothing runs as root and nothing goes over the network. On X11 the window blurs
a picture of what is behind it, which is kept in memory only while it is open.

To know your case from a neighbour's, it listens for a second or two every few
seconds while the AirPods are not connected, and recognises them by a key they give
to computers they are connected to. The key stays in
`~/.local/state/air-pod-control/keys.json`, which only you can read. Listening stops
while any other Bluetooth device is connected, unless it is a mouse, keyboard or
tablet. Turn it off with **Notice when my case opens** in the icon's menu.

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
