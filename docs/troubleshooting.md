# Troubleshooting

[Back to the project page](../README.md)

## It crackles, or sounds like a telephone

This is the one to check first. It feels like a bad Bluetooth connection and
usually isn't.

1. Click the bars at the top left of the window, or **Connection** in the icon's
   menu.
2. If it says **telephone mode**, click **Get full quality**, then **Turn off
   BlueALSA**, and enter your password.
3. The AirPods reconnect by themselves in a few seconds, in music mode.

<p align="center"><img src="full-quality.png" width="750" alt="The Connection page saying the sound is in telephone mode, then the offer to turn off BlueALSA, then the same page in music mode"></p>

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

## It breaks up, and you want to know why

Play something and open **Connection**. It checks the last minute at every step:

| | A warning here means |
|---|---|
| **Player** | Sound already had gaps when it arrived: the website, network or player |
| **Computer** | The computer was too busy to handle it in time |
| **Radio** | More was waiting to be sent than fits, so some was thrown away |
| **AirPods** | Never shown. They don't report what they receive, so suspect them only when the rest is green |

The sound is examined in memory while that page is open, and never stored or sent.
On Ubuntu the radio step can only show signal strength.

## Short gaps, every few seconds

Where there is a lot of Wi-Fi, sound has to wait for its turn on the air. PipeWire
lets very little of it wait and throws the rest away, which you hear as gaps. Air Pod
Control gives it more room each time sound starts. Ubuntu does not let one program
help another in this way (`kernel.yama.ptrace_scope` is 1), so there it cannot. On
every system it helps to be nearer the computer and to have its aerials attached.

We [reported it to PipeWire](https://gitlab.freedesktop.org/pipewire/pipewire/-/issues/5682),
with measurements, so that it can be solved for every headset.

## It still breaks up: try a USB Bluetooth adapter

The Bluetooth in some computers is simply slow to send, often because it shares one chip with Wi-Fi. On the computer this was written on, music-sized packets from the built-in Intel 8260 arrived 0.6 to 1.4 seconds late, and at worst over two. From a small USB adapter with Realtek's RTL8761B (Bluetooth 5.1) the same packets took 24 milliseconds.

1. Plug the adapter in. On Debian it may need `sudo apt install firmware-realtek`; plug it in again afterwards.
2. Turn the built-in one off for now, so that the AirPods pair with the new one: `bluetoothctl list` shows both, then `bluetoothctl`, `select` with the address of the old one, and `power off`.
3. Click the icon and connect your AirPods as you did the first time.

From then on the app uses the newer of the two adapters whenever both know your AirPods, and the built-in one when the USB adapter is not there. It also keeps adapters with this Realtek chip awake: they stop answering once Linux puts them to sleep.

## It stutters when the computer is busy

Sound should go ahead of other programs. If your sound system starts before you log
in, Linux refuses it that priority and it never asks again. Air Pod Control asks
again each time your AirPods connect. To check, run
`ps -eLo cls,rtprio,comm | grep data-loop`: `RR` or `FF` is right, `TS` is not. If it
stays `TS`, make sure the `rtkit` package is installed.

## The case shows no battery level

The case can only report through an AirPod that is inside it. Put one in with
the lid open. After that its last level stays, dimmed.

## They disconnect when I shut the case

AirPods hang up when the empty case shuts. Air Pod Control calls them back within
a few seconds, up to a minute and a half after they connect. Later than that it
leaves them, since a phone may have taken them: click **Connect**.

## Pairing fails every time

Some Bluetooth adapters pair with AirPods only in
classic mode. Set `ControllerMode = bredr` under `[General]` in
`/etc/bluetooth/main.conf` and restart `bluetooth`. Low Energy devices, such as
some mice, stop working while it is set.

## Calls sound worse than music

Bluetooth cannot carry full-quality music and a microphone at the same time.
While a program listens, both go through a narrower voice channel; when it stops,
music quality comes back by itself. The window names the program that is
listening. To keep music at full quality throughout, click the microphone at the
top of the window and choose another one.

On PipeWire with WirePlumber 0.5 or later (Debian 13, Ubuntu 26.04, Fedora) this
switching is automatic, and the AirPods become your microphone when they connect.
On older systems and PulseAudio, choose **AirPods** on that page when you want
them, and the voice channel stays on until you choose the other one.

## Nobody can hear me

Click the microphone at the top of the window, then **Test it**, and speak. If
the bars turn green the microphone works, and the program you are using is
listening to a different one: choose the default microphone in its settings.

## Something else

The window says what happened and what to try. For more detail:

```sh
air-pod-control --status                      # what the service knows
journalctl --user -u air-pod-control          # what it has been doing
```

Then choose **Report a problem** in the icon's menu. It opens the form on GitHub with
your version, system and AirPods model filled in, and nothing is posted until you
submit it. `--status` leaves out your AirPods' name and address; the journal does not.
