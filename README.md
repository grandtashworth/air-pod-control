<p align="center">
<picture><source media="(prefers-color-scheme: dark)" srcset="docs/header-dark.svg"><img src="docs/header-light.svg" width="100%" alt="Air Pod Control. AirPods, at home on Linux. Click the icon, follow the picture, and your sound moves over."></picture>
</p>

<p align="center">
<a href="https://github.com/grandtashworth/air-pod-control/releases/latest/download/air-pod-control.deb"><img src="docs/get-deb.svg" height="46" alt="Download for Debian and Ubuntu"></a>
&nbsp;
<a href="https://github.com/grandtashworth/air-pod-control/releases/latest/download/air-pod-control.rpm"><img src="docs/get-rpm.svg" height="46" alt="Download for Fedora"></a>
</p>

<p align="center">
<a href="https://github.com/grandtashworth/air-pod-control/releases/latest"><img src="https://img.shields.io/github/v/release/grandtashworth/air-pod-control?style=flat-square&label=version&color=0a84ff" alt="Latest version"></a>
<a href="https://github.com/grandtashworth/air-pod-control/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/grandtashworth/air-pod-control/build.yml?branch=main&style=flat-square&label=tests" alt="Test status"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/free%20software-GPL--3.0-0a84ff?style=flat-square" alt="Free software, GPL-3.0"></a>
</p>

<p align="center">
<a href="#install">Install</a> &nbsp;&nbsp; <a href="#connecting">Connecting</a> &nbsp;&nbsp; <a href="docs/troubleshooting.md">Troubleshooting</a> &nbsp;&nbsp; <a href="CHANGELOG.md">What's new</a> &nbsp;&nbsp; <a href="https://github.com/grandtashworth/air-pod-control/issues/new/choose">Report a problem</a>
</p>

<p align="center">
<picture><source media="(prefers-color-scheme: dark)" srcset="docs/demo-dark.webp"><img src="docs/demo-light.webp" width="400" alt="The window showing how to pair AirPods, then connecting and playing sound through them"></picture>
</p>

The window acts out each step and notices when your AirPods are ready. Whatever is
playing follows to them when they connect, and goes back to where it was when they
leave. After the first time, taking them out of the case can be enough.

<table>
<tr>
<td width="33%" align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/battery-dark.webp"><img src="docs/battery-light.webp" width="260" alt="Battery levels for left, right and case, and the noise control choices"></picture></td>
<td width="33%" align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/connection-dark.webp"><img src="docs/connection-light.webp" width="260" alt="The connection page, with a warning at the radio step"></picture></td>
<td width="33%" align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/microphone-dark.webp"><img src="docs/microphone-light.webp" width="260" alt="The microphone page, with a live meter"></picture></td>
</tr>
<tr>
<td valign="top"><b>Battery and noise control</b><br>Left, right and case levels. Noise cancellation, transparency or adaptive, on the models that have them.</td>
<td valign="top"><b>Finds where sound gets lost</b><br>Follows it from the player, through the computer, to the radio, and says which one is dropping it.</td>
<td valign="top"><b>Your microphone too</b><br>Calls use the AirPods while they are connected, and your own microphone again when they leave.</td>
</tr>
</table>

## What the icon tells you

<table>
<tr><td width="64" align="center"><img src="docs/icon-connected.png" width="40" alt=""></td><td><b>Connected.</b> Sound is going to your AirPods.</td></tr>
<tr><td align="center"><img src="docs/icon-one-out.png" width="40" alt=""></td><td><b>One is out.</b> The faded one. What was playing pauses, and carries on when you put it back.</td></tr>
<tr><td align="center"><img src="docs/icon-case.webp" width="40" alt=""></td><td><b>Your case is open.</b> Click to connect. It knows your case from other people's.</td></tr>
<tr><td align="center"><img src="docs/icon-low.png" width="40" alt=""></td><td><b>Battery at 20%.</b> With one notification.</td></tr>
<tr><td align="center"><img src="docs/icon-critical.png" width="40" alt=""></td><td><b>Battery at 10%.</b> Time to charge.</td></tr>
</table>

Pausing and noticing the case can each be turned off in the icon's menu.

## Install

**Debian 12 or later, Ubuntu 24.04 or later**

```sh
sudo wget -qO /etc/apt/sources.list.d/air-pod-control.sources https://grandtashworth.github.io/air-pod-control/air-pod-control.sources
sudo apt update
sudo apt install air-pod-control
```

**Fedora**

```sh
sudo curl -fsSLo /etc/yum.repos.d/air-pod-control.repo https://grandtashworth.github.io/air-pod-control/air-pod-control.repo
sudo dnf install air-pod-control
```

Then open **Air Pod Control** from the applications menu. After that the icon is there
each time you log in. New versions arrive with your system updates, and start the next
time you log in.

Already have it from a download? Run the same commands once to get updates from now on.
The buttons at the top still give you a single file, which does not update itself.

> [!NOTE]
> On GNOME the icon needs the
> [AppIndicator extension](https://extensions.gnome.org/extension/615/appindicator-support/).
> Without it, open the window from the applications menu.

Every version is installed and started on Debian 12 and 13, Ubuntu 24.04 and 26.04, and
Fedora 44 and 45 before it is released. Checksums and older versions are on the
[releases page](https://github.com/grandtashworth/air-pod-control/releases).

## Connecting

1. Put both AirPods in the case and open the lid.
2. Make the light flash white:
   - AirPods Pro 3 and AirPods 4: double-tap the front of the case.
   - Earlier models: hold the button on the back of the case.
3. Click **Connect**.

They stay paired with your phone too. Whichever device connects last has them.

> [!TIP]
> Tried so far with AirPods Pro 3. Other models should work. If you have some,
> [tell us how it went](https://github.com/grandtashworth/air-pod-control/issues/new?template=works.yml): it takes a minute and
> helps the next person.

## If something is wrong

| | |
|---|---|
| It crackles, or sounds like a telephone | [Check this first](docs/troubleshooting.md#it-crackles-or-sounds-like-a-telephone). Usually quick to fix |
| It breaks up | [Find out where](docs/troubleshooting.md#it-breaks-up-and-you-want-to-know-why) |
| Short gaps, every few seconds | [Crowded Wi-Fi](docs/troubleshooting.md#short-gaps-every-few-seconds) |
| It stutters when the computer is busy | [Priority for sound](docs/troubleshooting.md#it-stutters-when-the-computer-is-busy) |
| They disconnect when I shut the case | [Why, and what happens next](docs/troubleshooting.md#they-disconnect-when-i-shut-the-case) |
| Pairing fails every time | [Bluetooth settings](docs/troubleshooting.md#pairing-fails-every-time) |
| Calls sound worse than music | [One or the other](docs/troubleshooting.md#calls-sound-worse-than-music) |
| Nobody can hear me | [Test the microphone](docs/troubleshooting.md#nobody-can-hear-me) |
| Something else | **Report a problem** in the icon's menu, or [here](https://github.com/grandtashworth/air-pod-control/issues/new/choose) |

## How it works

```mermaid
flowchart TB
    icon["Icon and window"] <-->|D-Bus| service["Background service"]
    service -->|"connect, search"| bluez["BlueZ"]
    service -->|"move the sound"| sound["PipeWire or PulseAudio"]
    service <-->|"battery, noise control"| pods(("AirPods"))
    bluez <--> pods
    sound ==>|music| pods
```

The service runs as you, never as root, and nothing goes over the network. The window
only draws what the service reports. On X11 it blurs a picture of what is behind it,
which is kept in memory only while it is open.

<details>
<summary><b>How it knows your case from a neighbour's</b></summary>
<br>

To know your case from a neighbour's, it listens for a second or two every few
seconds while the AirPods are not connected, and recognises them by a key they give
to computers they are connected to. The key stays in
`~/.local/state/air-pod-control/keys.json`, which only you can read. Listening stops
while any other Bluetooth device is connected, unless it is a mouse, keyboard or
tablet. Turn it off with **Notice when my case opens** in the icon's menu.

</details>

## Take part

[Report a problem, suggest something, or change the code](CONTRIBUTING.md). All of it is welcome.

## Credits

The battery and noise control messages were worked out by the
[LibrePods](https://github.com/librepods-org/librepods) project and
[AAP-Protocol-Definition](https://github.com/tyalie/AAP-Protocol-Definition).
This is a separate program that shares no code with them.

GPL-3.0. Not made by, or connected with, Apple Inc. AirPods is a trademark of
Apple Inc. The artwork is original and drawn in code.
