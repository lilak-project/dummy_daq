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

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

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
        url, token = envelope.get("elog_url"), envelope.get("elog_token")
        if not url or not token:
            return JSONResponse(status_code=400,
                                content={"detail": "elog_url and elog_token are both required"})
        elog.save_credentials(r, url, token)
        log.info("[%s] elog credentials stored; runs will be pushed to %s", r.key, url)
        return {"ok": True}

    # Anything else is a data request (mode = task | snapshot | realtime). Answer
    # from state we already hold — elog gives a webhook 5 seconds.
    return elog.status_reply(r, envelope.get("run_number"))


@app.post("/api/{role}/run/start", tags=["run"])
def run_start(role: str, seconds: float = 0) -> dict:
    """`seconds` > 0 closes the run on its own; 0 leaves it open."""
    return elog.start_run(_role(role), seconds if seconds > 0 else None)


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


_PAGE = """<!doctype html><html><head><meta charset="utf-8">
<title>{label}</title>
<style>
 :root {{ color-scheme: light dark; }}
 body {{ font: 15px/1.5 system-ui, sans-serif; margin: 0; padding: 28px; }}
 .wrap {{ max-width: 720px; margin: 0 auto; }}
 h1 {{ font-size: 19px; margin: 0 0 2px; }}
 .sub {{ color: #888; font-size: 13px; margin-bottom: 18px; }}
 .row {{ border: 1px solid #8884; border-radius: 12px; padding: 14px 16px; margin-bottom: 10px;
         display: grid; grid-template-columns: 1fr auto; gap: 10px; align-items: center; }}
 .name {{ font-weight: 600; }}
 .kind {{ color: #888; font-size: 12px; font-family: ui-monospace, monospace; }}
 .state {{ font-size: 13px; margin-top: 3px; }}
 .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }}
 button {{ font: inherit; padding: 7px 15px; border-radius: 8px; border: 1px solid #8886;
           background: #8881; cursor: pointer; margin-left: 6px; }}
 button:disabled {{ opacity: .4; cursor: default; }}
 input {{ font: inherit; width: 68px; padding: 6px 8px; border-radius: 8px;
          border: 1px solid #8886; background: transparent; color: inherit; }}
 pre {{ margin: 6px 0 0; font-size: 11.5px; color: #888; white-space: pre-wrap; }}
</style></head><body><div class="wrap">
<h1>{label}</h1>
<div class="sub">stand-in DAQs for exercising the elog chain — one service, one card</div>
<div id="rows"></div>
</div><script>
// Served directly this is empty; behind the portal it is "/p/<name>".
const BASE = window.__PORTAL_BASE__ || "";
const $ = (id) => document.getElementById(id);
let ROLES = [];

async function draw() {{
  ROLES = await fetch(BASE + "/api/roles").then((r) => r.json());
  $("rows").innerHTML = ROLES.map((r) => `
    <div class="row">
      <div>
        <div class="name">${{r.label}} <span class="kind">${{r.kind}}</span></div>
        <div class="state" id="st-${{r.key}}">…</div>
        <pre id="rd-${{r.key}}"></pre>
      </div>
      <div>
        <input id="sec-${{r.key}}" type="number" min="0" step="5" value="30" title="seconds; 0 = open-ended">
        <button id="go-${{r.key}}">Start</button>
        <button id="halt-${{r.key}}">Stop</button>
      </div>
    </div>`).join("");
  for (const r of ROLES) {{
    $("go-" + r.key).onclick = async () => {{
      const s = parseFloat($("sec-" + r.key).value) || 0;
      await fetch(BASE + "/api/" + r.key + "/run/start?seconds=" + s, {{ method: "POST" }});
      poll();
    }};
    $("halt-" + r.key).onclick = async () => {{
      await fetch(BASE + "/api/" + r.key + "/run/stop", {{ method: "POST" }}); poll();
    }};
  }}
  poll();
}}

async function poll() {{
  for (const r of ROLES) {{
    try {{
      const s = await fetch(BASE + "/api/" + r.key + "/status").then((x) => x.json());
      $("st-" + r.key).innerHTML =
        '<span class="dot" style="background:' + (s.active ? "#2f9e44" : "#999") + '"></span>'
        + (s.active ? "running" : "idle") + " · run " + (s.number || 0)
        + (s.remaining_s != null ? " · " + s.remaining_s.toFixed(0) + "s left" : "");
      $("rd-" + r.key).textContent = Object.entries(s.readings)
        .map(([k, v]) => k.padEnd(14) + v).join("   ");
      $("go-" + r.key).disabled = s.active;
      $("halt-" + r.key).disabled = !s.active;
    }} catch (e) {{ $("st-" + r.key).textContent = "unreachable"; }}
  }}
}}
draw(); setInterval(poll, 3000);
</script></body></html>"""


@app.get("/", response_class=HTMLResponse, tags=["ui"])
def index() -> str:
    return _PAGE.format(label=config.LABEL)
