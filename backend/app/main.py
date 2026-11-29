"""A stand-in DAQ rig, for exercising the elog logging chain end to end.

ONE portal service carrying SEVERAL roles — a main system, and named systems
beside it. Three registrations of one codebase would put three cards on the home
screen for what is really one test rig, so the roles live behind paths here
(`/api/<role>/…`) and the portal sees a single service. elog still registers them
separately, which is the point: the topology under test is several systems, not
one.

It holds no hardware and reads nothing real. Its numbers are invented but stable
within a run, so a log filed twice during one run says the same thing twice —
which is what makes a logbook test readable.
"""
from __future__ import annotations

import logging
import threading

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import config, elog

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("dummy")

app = FastAPI(title=f"{config.LABEL} (stand-in)", version="2.0.0")


def _role(name: str):
    role = config.ROLES.get(name)
    if role is None:
        raise HTTPException(404, f"no such role {name!r}; have {sorted(config.ROLES)}")
    return role


@app.on_event("startup")
def _start_watcher() -> None:
    elog.watch_timed_runs()
    # A run the leader began while we were down is followed now.
    threading.Thread(target=elog.link.catch_up, name="run-catch-up", daemon=True).start()


app.include_router(elog.link.router())


@app.post("/api/run/attach", tags=["run"])
def run_attach(leader: str = "") -> dict:
    """Follow `leader`'s runs (a portal service name); empty stops following."""
    try:
        return elog.link.attach(leader) if leader else elog.link.detach()
    except Exception as err:  # noqa: BLE001 -- the leader's answer, shown as it is
        raise HTTPException(502, f"cannot attach to {leader!r}: {err}") from None


@app.get("/api/health", tags=["meta"])
def health() -> dict:
    return {
        "ok": True,
        "label": config.LABEL,
        "roles": [
            {"key": r.key, "label": r.label, "kind": r.kind,
             "run_active": bool(elog.load_run(r).get("active")),
             "run_number": elog.load_run(r).get("number") or 0,
             "elog_registered": bool(elog.load_credentials(r).get("elog_token"))}
            for r in config.ROLES.values()
        ],
    }


@app.get("/api/roles", tags=["meta"])
def roles() -> list[dict]:
    """What this rig is pretending to be — the console builds itself from this."""
    return [{"key": r.key, "label": r.label, "kind": r.kind} for r in config.ROLES.values()]


@app.post("/api/{role}/elog", tags=["elog"])
async def elog_endpoint(role: str, request: Request):
    """Everything elog asks, on one URL per role, switched on the envelope."""
    r = _role(role)
    try:
        envelope = await request.json()
    except Exception:
        envelope = {}
    event = envelope.get("event")

    if event == "elog_handshake":
        return elog.handshake_payload(r)

    if event == "elog_credentials":
        return elog._link(r).take_credentials(envelope)

    # Anything else is a data request (mode = task | snapshot | realtime). Answer
    # from state we already hold — elog gives a webhook 5 seconds.
    return elog.status_reply(r, envelope.get("run_number"))


@app.post("/api/{role}/run/start", tags=["run"])
def run_start(role: str, seconds: float = 0) -> dict:
    """`seconds` > 0 closes the run on its own; 0 leaves it open."""
    return elog.start_run(_role(role), seconds if seconds > 0 else None)


@app.post("/api/{role}/run/next", tags=["run"])
def run_next(role: str, number: int) -> dict:
    """Set the number the NEXT run takes; the last run keeps its own number.
    Nothing is pushed. Refused while a run is open: its number is already in elog."""
    r = _role(role)
    run = elog.load_run(r)
    if run.get("active"):
        raise HTTPException(409, "a run is open; stop it first")
    if number < 1:
        raise HTTPException(400, "run numbers start at 1")
    run["next"] = number
    elog.save_run(r, run)
    return run


@app.post("/api/{role}/run/stop", tags=["run"])
def run_stop(role: str) -> dict:
    return elog.stop_run(_role(role))


@app.get("/api/{role}/status", tags=["run"])
def status(role: str) -> dict:
    import time
    r = _role(role)
    run = elog.load_run(r)
    remaining = None
    if run.get("active") and run.get("stop_at"):
        remaining = max(0.0, round(run["stop_at"] - time.time(), 1))
    return {**run, "key": r.key, "label": r.label, "kind": r.kind,
            "remaining_s": remaining, "readings": elog.readings(r)}


class UiFiles(StaticFiles):
    """The built console (frontend/, NEON). The HTML is revalidated on every
    load so a redeploy is picked up; the fingerprinted assets cache hard."""

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if path.endswith(".html") or path in ("", "."):
            response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response


_UI = config.BACKEND_ROOT.parent / "frontend" / "dist"
if _UI.is_dir():
    # Mounted last so it never shadows /api.
    app.mount("/", UiFiles(directory=_UI, html=True), name="ui")
else:
    log.warning("console not built at %s - run `npm run build` in frontend/", _UI)

    @app.get("/", tags=["ui"])
    def missing_ui() -> dict:
        return {"detail": "console not built: run `npm install && npm run build` in frontend/"}
