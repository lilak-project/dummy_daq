"""The elog side of a stand-in DAQ: answer what elog asks, push what it owns.

Deliberately the same wire contract the real services implement, because the
point of this service is to exercise THAT — one endpoint, `POST /api/elog`,
switching on the envelope:

    {"event": "elog_handshake"}    -> who I am and, for a pull service, what
                                      fields my log format should have
    {"event": "elog_credentials"}  -> the token elog issues a system, stored so
                                      run boundaries can be pushed back
    {format_id, mode, run_number}  -> a data request; answer from the state we
                                      already hold, never by going and looking
                                      (elog's webhook budget is 5 s)
"""
from __future__ import annotations

import json
import random
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any, Optional

from . import config, portal_peer

LOG_TYPE_START, LOG_TYPE_END = 12, 13
TIMEOUT = 5.0


# ── State ────────────────────────────────────────────────────────────────────
def _read(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def load_credentials(role) -> dict:
    return _read(role.credentials, {})


def save_credentials(role, elog_url: str, elog_token: str) -> None:
    role.dir.mkdir(parents=True, exist_ok=True)
    role.credentials.write_text(
        json.dumps({"elog_url": elog_url, "elog_token": elog_token}, indent=2) + "\n")


def load_run(role) -> dict:
    return _read(role.runstate, {"number": 0, "active": False, "started_at": None,
                                 "stopped_at": None, "stop_at": None})


def save_run(role, state: dict) -> None:
    role.dir.mkdir(parents=True, exist_ok=True)
    role.runstate.write_text(json.dumps(state, indent=2) + "\n")


# ── Readings ─────────────────────────────────────────────────────────────────
# Invented, but stable within a run and plausible: a logbook test is worthless if
# every reading is a fresh random number with no relationship to the run.
def readings(role) -> dict:
    run = load_run(role)
    seed = (run.get("number") or 0) * 31 + (0 if run.get("active") else 7)
    rng = random.Random(seed)
    elapsed = 0.0
    if run.get("started_at"):
        end = run.get("stopped_at") or min(time.time(), run.get("stop_at") or time.time())
        elapsed = max(0.0, end - run["started_at"])
    return {
        "run_number": run.get("number") or 0,
        "state": "running" if run.get("active") else "idle",
        "elapsed_s": round(elapsed, 1),
        # The role's own rate, give or take 10 %, fresh on every read while a
        # run is open: a rate that wanders is what a live screen is meant to show.
        # Nothing triggers while no run is open.
        "trigger_rate": round(role.rate * random.uniform(0.9, 1.1), 1) if run.get("active") else 0.0,
        "dead_time": round(rng.uniform(0.5, 8.0), 2),
        "events": int(elapsed * role.rate),
    }


#: What a PULL service declares at handshake. A system declares none: elog builds
#: its Start/End formats from the seed instead (sync_system_formats).
LOG_FIELDS = [
    {"key": "run_number",   "label": "Run",        "type": "number"},
    {"key": "state",        "label": "State",      "type": "text"},
    {"key": "elapsed_s",    "label": "Elapsed",    "type": "number_entry", "unit": "s",  "metric": True},
    {"key": "trigger_rate", "label": "Trigger",    "type": "number_entry", "unit": "Hz", "metric": True},
    {"key": "dead_time",    "label": "Dead time",  "type": "number_entry", "unit": "%",  "metric": True},
    {"key": "events",       "label": "Events",     "type": "number",                     "metric": True},
]


def handshake_payload(role) -> dict:
    return {
        "name": role.label,
        "description": f"Stand-in {role.kind.replace('_', ' ')} for exercising the elog chain.",
        "is_system": role.is_system,
        "log_fields": [] if role.is_system else LOG_FIELDS,
    }


def status_reply(role, run_number: Optional[int] = None) -> dict:
    r = readings(role)
    return {
        "title": f"{role.label} · run {r['run_number']} {r['state']}",
        "body": "\n".join(f"{k}: {v}" for k, v in r.items()),
        "fields": {
            "run_number":   r["run_number"],
            "state":        r["state"],
            "elapsed_s":    {"single": r["elapsed_s"]},
            "trigger_rate": {"single": r["trigger_rate"]},
            "dead_time":    {"single": r["dead_time"]},
            "events":       r["events"],
        },
    }


# ── Push (systems only) ──────────────────────────────────────────────────────
def _post(role, log_type: int, run_number: int, title: str, body: str,
          fields: dict | None = None) -> None:
    creds = load_credentials(role)
    url, token = creds.get("elog_url"), creds.get("elog_token")
    if not url or not token:
        print(f"[elog:{role.key}] no credentials yet; run {run_number} not pushed", flush=True)
        return
    try:
        target = portal_peer.resolve(url.rstrip("/")) + "/api/logs"
    except portal_peer.PortalPeerError as err:
        print(f"[elog:{role.key}] cannot reach elog: {err}", flush=True)
        return
    envelope = {"title": title, "body": body, "log_type": log_type,
                "run_number": run_number, "is_auto": True}
    if fields:
        envelope["format_fields"] = fields
    req = urllib.request.Request(
        target, data=json.dumps(envelope).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as answer:
            print(f"[elog:{role.key}] run {run_number} {'start' if log_type == LOG_TYPE_START else 'end'}"
                  f" -> HTTP {answer.status}", flush=True)
    except (urllib.error.URLError, OSError) as err:
        # A logbook being unreachable is never the DAQ's problem.
        print(f"[elog:{role.key}] push failed for run {run_number}: {err}", flush=True)


def push(role, log_type: int, run_number: int, title: str, body: str, fields=None) -> None:
    threading.Thread(target=_post, args=(role, log_type, run_number, title, body, fields),
                     name=f"elog-push-{role.key}-{run_number}", daemon=True).start()


def start_run(role, seconds: Optional[float] = None) -> dict:
    """Open a run. With `seconds`, it closes itself — a timed run, so a test can
    be set going and left alone instead of watched for the Stop button."""
    now = time.time()
    run = load_run(role)
    # A number set ahead (`next`, from the console) wins once, then the count goes on.
    run.update(number=run.pop("next", None) or (run.get("number") or 0) + 1, active=True, started_at=now,
               stopped_at=None, stop_at=(now + seconds) if seconds else None)
    save_run(role, run)
    if role.is_system:
        body = [f"started: {datetime.now(timezone.utc).isoformat(timespec='seconds')}"]
        if seconds:
            body.append(f"timed run: {seconds:g} s")
        push(role, LOG_TYPE_START, run["number"],
             f"{role.label} · Run {run['number']}", "\n".join(body))
    return run


def stop_run(role) -> dict:
    run = load_run(role)
    if not run.get("active"):
        return run
    # A timed run ends at its deadline, not when the watcher (once a second)
    # gets round to it -- a 30 s run is 30 s long.
    end = min(time.time(), run["stop_at"]) if run.get("stop_at") else time.time()
    run.update(active=False, stopped_at=end, stop_at=None)
    save_run(role, run)
    if role.is_system:
        r = readings(role)
        # Start and End carry the same base, so the pair reads together in a list.
        push(role, LOG_TYPE_END, run["number"],
             f"{role.label} · Run {run['number']} — finished",
             "\n".join(f"{k}: {v}" for k, v in r.items()))
    return run


def watch_timed_runs(interval: float = 1.0) -> threading.Thread:
    """Close a timed run when its clock runs out — for every role.

    A polling thread rather than a Timer: the deadline lives in the run state on
    disk, so a restart mid-run still closes it (a lost Timer would leave the run
    open for ever, and an open run that never ends is the one state a logbook
    test must not produce by accident).
    """
    def loop() -> None:
        while True:
            time.sleep(interval)
            for role in config.ROLES.values():
                try:
                    run = load_run(role)
                    if run.get("active") and run.get("stop_at") and time.time() >= run["stop_at"]:
                        print(f"[run:{role.key}] timed run {run['number']} reached its end", flush=True)
                        stop_run(role)
                except Exception as exc:                  # noqa: BLE001 — never die
                    print(f"[run:{role.key}] watcher: {exc}", flush=True)

    thread = threading.Thread(target=loop, name="timed-run-watch", daemon=True)
    thread.start()
    return thread
