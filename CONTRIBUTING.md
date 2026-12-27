# Taking part

## Report a problem

Choose **Report a problem** in the icon's menu, or use [this form](https://github.com/grandtashworth/air-pod-control/issues/new?template=problem.yml).
From the menu, your version, system and AirPods model are already filled in. Nothing
is posted until you submit it.

[Troubleshooting](docs/troubleshooting.md) may have the answer already.

Please leave out your AirPods' name and address. `air-pod-control --status` does that for
you; `journalctl` and `bluetoothctl` do not.

## Say that it works

Only AirPods Pro 3 have been tried so far. If you have others,
[tell us how they did](https://github.com/grandtashworth/air-pod-control/issues/new?template=works.yml), good or bad.

## Suggest something

[Say what you are trying to do](https://github.com/grandtashworth/air-pod-control/issues/new?template=idea.yml), more than how it should work.

## Change the code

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

Before that, add the version to `CHANGELOG.md`, in words for the people who use it: the
release page shows that text. After changing the artwork or the windows, run
`python3 tests/pictures.py` to redraw the project page.
