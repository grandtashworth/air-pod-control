import sys

USAGE = """Air Pod Control: AirPods on Linux, from the notification area.

  air-pod-control             open the window (and put the icon in place)
  air-pod-control --hidden    only put the icon in place; used at login
  air-pod-control --status    print what the background service knows, as JSON
  air-pod-control --daemon    be the background service
  air-pod-control --version
"""


def main():
    args = sys.argv[1:]
    if not args or args == ["--hidden"]:
        from .tray import main as run
    elif args == ["--daemon"]:
        from .daemon import main as run
    elif args == ["--status"]:
        run = status
    elif args == ["--version"]:
        from . import __version__

        print("air-pod-control", __version__)
        return 0
    else:
        print(USAGE, end="", file=sys.stdout if args in (["--help"], ["-h"]) else sys.stderr)
        return 0 if args in (["--help"], ["-h"]) else 2
    return run()


def status():
    import json

    from gi.repository import Gio, GLib

    from . import BUS_NAME, INTERFACE, OBJECT_PATH, __version__

    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        reply = bus.call_sync(BUS_NAME, OBJECT_PATH, INTERFACE, "GetState", None, None, 0, 10000, None)
    except GLib.Error as e:
        print("The background service is not answering:", e.message, file=sys.stderr)
        return 1
    state = json.loads(reply.unpack()[0])
    if state["device"]:  # people paste this into bug reports
        state["device"] = {"model": state["device"]["model"]}
    print(json.dumps({"version": __version__, **state}, indent=2))
    return 0


sys.exit(main())
