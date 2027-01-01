# CLAUDE.md

AirPods on Linux: a user service plus a tray icon, in Python with PyQt6 and
PyGObject from the distribution. `README.md` says what it does and how to run,
test and release it.

- Use `/usr/bin/python3`. Conda's has no `gi`.
- `daemon.py` owns every decision and publishes one JSON state. `panel.py` only
  draws it. A new state needs words in `panel.py` and an entry in `tests/shots.py`.
- The daemon never blocks on Bluetooth. Every step checks `self.attempt`, which
  goes up to abandon what is in flight.
- BlueZ facts that are easy to break: stop searching before pairing; `RSSI` is
  how a device heard in this scan is told from a remembered one; `Icon` tells the
  audio side of AirPods from their Low Energy advert.
- Match AirPods only. Beats headphones and speakers send the same adverts.
- BlueALSA is turned off only when the person clicks the button. Some people use it.
- Never run `tests/flow.sh` or `tests/window.sh` outside `tests/container.sh`:
  they start a sound server. They refuse if they see a sound card.
- `Panel.closeEvent` refuses to close, so quit with `app.exit(0)`, not `quit()`.
- Look at a change: `python3 tests/shots.py /tmp/shots`, then read `sheet-light.png`.
- After changing the artwork run `packaging/icon.py` and `tests/pictures.py`.
- A release needs an entry in `CHANGELOG.md`; the build fails without one. `air-pod-control.deb`
  and `.rpm` are fixed names that the README links to: keep them on every release.
- `report_form` puts answers in a web address: never the AirPods' name or address.
- `journey.py` and `health.py` say which step loses sound: player, computer or radio.
  Never write that nothing is being lost: AirPods do not report what they receive.
  A borrowed socket keeps the channel open, so hold it for two seconds at most.
- Classic Bluetooth carries music or a microphone, not both. WirePlumber 0.5 changes
  mode when a program opens `bluez_input.*`; making that the default input is enough.
  Outputs and inputs vanish for a moment during the change: that is not a disconnect.
- The microphone test measures loudness and never stores or sends sound. Keep it so.
- AirPods hang up when their empty case shuts (seen on Pro 3). `_should_call_back` tells
  that from being put away by where each AirPod says it is.
- Ear places arrive in the order of the last battery message, which can change. `Link`
  turns them into left and right; nothing else should read them raw.
- `players.py` only resumes what it paused, and only while sound goes to the AirPods.
- `nearby.py` listens for the case only when nothing but a mouse or keyboard is
  connected: it adds milliseconds that a MIDI keyboard would show. Keep it so. The
  identity key is private: never put it in the state, a log or `--status`.
- Signal strength cannot tell whose AirPods those are; worn ones came in at -79 dBm.
- `buffer.py` enlarges the send buffer of PipeWire's A2DP socket, which discards sound
  when full. The socket is new each time sound starts, so it follows BlueZ's
  `MediaTransport1.State`. PipeWire keeps the old size in mind, so after a long stall
  the bitpool stays lower until sound starts anew. Measured by RTP sequence numbers in a `btmon` capture:
  3, 5 and 9 gaps in 14 s before, none after; one stall longer than the buffer in the
  next minute. Containers forbid `pidfd_getfd`, so that unit test skips there. On Bluetooth sockets `TIOCOUTQ` is the
  room left, not the bytes waiting.
- PipeWire started before login (lingering) is refused real-time priority for good.
  `priority.py` asks rtkit again at each connection. The AirPods' own sound runs in
  WirePlumber's `data-loop`, not PipeWire's.
- Install tests must run as an ordinary user. 0.1.0 shipped a folder only root
  could read and tests run as root passed. dpkg keeps a folder's old mode on upgrade.
- Each adapter has its own pairings. `Bluez.adapter` chooses one and `devices()` shows only
  what that one knows. USB numbers change (hci1, then hci3), so never remember them.
- `packaging/udev.rules` keeps RTL8761B adapters awake. btusb allows sleep as it binds, so
  a rule on "add" comes too early.
- `tools/metrics.py` and `metrics.json` are the project's own numbers, from GitHub and this
  computer only. The app itself reports nothing to anybody. Keep it so.
- BlueZ refuses `Powered` while rfkill blocks the adapter. `rfkill.py` lifts a software block on that
  adapter alone, and only when the person presses the button.
- PulseAudio makes the AirPods the default by itself as they connect, and ties a program to any output
  it is moved to. `_switch` therefore moves only what did not go along, and `gather` fetches what was
  stranded on an unplugged socket. `tests/container.sh pulse` runs this on a real PulseAudio.
- AirPods can reconnect without A2DP (seen with PulseAudio after a restart). `Device1.Connect` on a
  connected device opens what is missing; `_await_sound` asks twice.
- A release also publishes the apt and dnf repository to GitHub Pages, signed with the `REPOSITORY_KEY`
  secret. Its public half is `packaging/repository.asc`; changing the key cuts off everybody who has it.
- Only `search.py` starts and stops searching. BlueZ holds back the answer to `StartDiscovery` while
  the radio calls a device that is off, and refuses `StopDiscovery` until then.
