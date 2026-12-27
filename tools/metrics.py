#!/usr/bin/env python3
"""This project's own numbers, for whoever asks. It only reads. metrics.json says what each one means.

  tools/metrics.py          as JSON: {"t": when, "rows": [...]}
  tools/metrics.py --say    the same, for a person

The app reports nothing to anybody, and that is on purpose. What is counted here is what GitHub
counts anyway (downloads, visits to the project page, issues), read with `gh`, and whether the
app is well on the computer this runs on. Never the AirPods' name or address.
"""
import json
import subprocess
import sys
import time

REPO = "repos/grandtashworth/air-pod-control"
# Package downloads up to 27 Dec 2026, before anybody was told about the project: our own tests and machines.
BEFORE = 57


def run(*command):
    p = subprocess.run(command, capture_output=True, text=True, timeout=60)
    if p.returncode:
        raise RuntimeError((p.stderr.strip() or "no answer").splitlines()[0][:200])
    return p.stdout


def github(path, pages=False):
    if pages:  # one item a line, from every page
        return [json.loads(x) for x in run("gh", "api", REPO + path, "--paginate", "--jq", ".[]").splitlines()]
    return json.loads(run("gh", "api", REPO + path))


def downloads():
    kinds = {"deb": 0, "rpm": 0}
    releases = github("/releases?per_page=100", pages=True)
    for asset in (a for r in releases for a in r["assets"]):
        kind = asset["name"].rsplit(".", 1)[-1]
        if kind in kinds:
            kinds[kind] += asset["download_count"]
    new = max(0, sum(kinds.values()) - BEFORE)
    return "ok", f"{new} downloads since 27 Dec 2026", {"downloads": new, "all_deb": kinds["deb"], "all_rpm": kinds["rpm"]}


def visits():
    v = github("/traffic/views")
    return "ok", f"{v['uniques']} people saw the project page in 14 days", {"visits": v["uniques"], "views": v["count"]}


def sources():
    found = {r["referrer"][:60]: r["uniques"] for r in github("/traffic/popular/referrers")}
    return "ok", ", ".join(f"{k} {n}" for k, n in found.items()) or "nobody came from another site yet", found


def people():
    stars = github("")["stargazers_count"]
    issues = [i for i in github("/issues?state=all&per_page=100", pages=True) if "pull_request" not in i]

    def count(label, state=("open", "closed")):
        return sum(i["state"] in state and label in [x["name"] for x in i["labels"]] for i in issues)

    m = {"stars": stars, "tested": count("tested"), "problems": count("bug"), "problems_open": count("bug", ("open",))}
    return ("warn" if m["problems_open"] else "ok",
            f"{m['problems_open']} open problems, {m['tested']} reports from people who tried it, {stars} stars", m)


def checks():
    runs = github("/actions/runs?branch=main&status=completed&per_page=20")["workflow_runs"]
    fine = sum(r["conclusion"] == "success" for r in runs)
    good = bool(runs) and runs[0]["conclusion"] == "success"
    return "ok" if good else "crit", f"the last build {'passed' if good else 'failed'}", {"fine": fine, "of": len(runs)}


def here():
    try:
        state = json.loads(run("air-pod-control", "--status"))
    except RuntimeError:  # installed, but the service does not answer
        return "crit", "the background service is not answering", {"running": 0}
    wrong = bool(state["error"])
    m = {"running": 1, "connected": int(state["phase"] == "connected"), "error": int(wrong)}
    signal = (state.get("health") or {}).get("signal")
    if signal is not None:
        m["signal"] = signal
    return "warn" if wrong else "ok", f"version {state['version']} is running, {state['phase']}", m


def main():
    rows = []
    for part, ask in {"downloads": downloads, "visits": visits, "from": sources, "people": people,
                      "checks": checks, "here": here}.items():
        try:
            status, message, numbers = ask()
        except (RuntimeError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
            # Not knowing is not the same as zero, so there are no numbers.
            status, message, numbers = "warn", f"could not ask: {e}", {}
        rows.append({"part": part, "status": status, "message": message, "metrics": numbers,
                     "why": {"group": "Program", "project": "air-pod-control"}})
    if "--say" in sys.argv[1:]:
        for r in rows:
            print(f"{r['part']:<10} {r['status']:<5} {r['message']}")
    else:
        print(json.dumps({"t": int(time.time()), "rows": rows}))


if __name__ == "__main__":
    main()
