"""A stand-in DAQ, for exercising the elog logging chain end to end.

Three registrations share this one file — a main system, a named system and a
pull service — because the thing under test is the CHAIN, and three copies of a
fake DAQ would be three things to keep in step. What each instance is comes from
DUMMY_ROLE (see config).

It holds no hardware and reads nothing real. Its numbers are invented but stable
within a run, so a log filed twice during one run says the same thing twice —
which is what makes a logbook test readable.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

from . import config, elog

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("dummy")

app = FastAPI(title=f"Dummy DAQ · {config.LABEL}", version="1.0.0")


@app.get("/api/health", tags=["meta"])
def health() -> dict:
    run = elog.load_run()
    return {
        "ok": True,
        "name": config.NAME,
        "label": config.LABEL,
        "role": config.ROLE,
        "run_active": bool(run.get("active")),
        "run_number": run.get("number") or 0,
        "elog_registered": bool(elog.load_credentials().get("elog_token")),
    }


@app.post("/api/elog", tags=["elog"])
async def elog_endpoint(request: Request):
    """Everything elog asks, on one URL, switched on the envelope (§ elog.py)."""
    try:
        envelope = await request.json()
    except Exception:
        envelope = {}
    event = envelope.get("event")

    if event == "elog_handshake":
        return elog.handshake_payload()

    if event == "elog_credentials":
        url, token = envelope.get("elog_url"), envelope.get("elog_token")
        if not url or not token:
            return JSONResponse(status_code=400,
                                content={"detail": "elog_url and elog_token are both required"})
        elog.save_credentials(url, token)
        log.info("elog credentials stored; runs will be pushed to %s", url)
        return {"ok": True}

    # Anything else is a data request (mode = task | snapshot | realtime). Answer
    # from state we already hold — elog gives a webhook 5 seconds.
    return elog.status_reply(envelope.get("run_number"))


@app.on_event("startup")
def _start_watcher() -> None:
    elog.watch_timed_runs()


@app.post("/api/run/start", tags=["run"])
def run_start(seconds: float = 0) -> dict:
    """`seconds` > 0 closes the run on its own; 0 leaves it open."""
    return elog.start_run(seconds if seconds > 0 else None)


@app.post("/api/run/stop", tags=["run"])
def run_stop() -> dict:
    return elog.stop_run()


@app.get("/api/peers", tags=["meta"])
def peers() -> list[dict]:
    """The other stand-ins registered on this portal, so one page can drive them all.

    Discovered from the portal's own service manifests rather than a list kept
    here: a dummy is any managed service whose start recipe sets DUMMY_ROLE, so
    adding a fourth needs no change to this file. Returns [] when we were not
    started by the portal — then the page controls only itself, which is all it
    can reach anyway.
    """
    root = os.environ.get("PORTAL_DATA_ROOT")
    if not root:
        return []
    found = []
    for manifest in sorted(Path(root).glob("*/service.json")):
        try:
            m = json.loads(manifest.read_text())
        except (OSError, ValueError):
            continue
        env = ((m.get("start") or {}).get("env") or {})
        role = env.get("DUMMY_ROLE")
        if not role:
            continue
        found.append({
            "name": manifest.parent.name,
            "label": m.get("label") or env.get("DUMMY_LABEL") or manifest.parent.name,
            "role": role,
            "self": manifest.parent.name == config.NAME,
        })
    # main system first, then named systems, then pull services — the order a run
    # actually happens in.
    order = {"main_system": 0, "system": 1, "service": 2}
    return sorted(found, key=lambda d: (order.get(d["role"], 9), d["label"]))


@app.get("/api/status", tags=["run"])
def status() -> dict:
    run = elog.load_run()
    remaining = None
    if run.get("active") and run.get("stop_at"):
        remaining = max(0.0, round(run["stop_at"] - time.time(), 1))
    return {**run, "remaining_s": remaining, "readings": elog.readings()}


_PAGE = """<!doctype html><html><head><meta charset="utf-8">
<title>Dummy DAQ console</title>
<style>
 :root {{ color-scheme: light dark; }}
 body {{ font: 15px/1.5 system-ui, sans-serif; margin: 0; padding: 28px; }}
 .wrap {{ max-width: 720px; margin: 0 auto; }}
 h1 {{ font-size: 19px; margin: 0 0 2px; }}
 .sub {{ color: #888; font-size: 13px; margin-bottom: 18px; }}
 .row {{ border: 1px solid #8884; border-radius: 12px; padding: 14px 16px; margin-bottom: 10px;
         display: grid; grid-template-columns: 1fr auto; gap: 10px; align-items: center; }}
 .row.self {{ border-color: #8888; background: #8881; }}
 .name {{ font-weight: 600; }}
 .role {{ color: #888; font-size: 12px; font-family: ui-monospace, monospace; }}
 .state {{ font-size: 13px; margin-top: 3px; }}
 .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 6px; }}
 button {{ font: inherit; padding: 7px 15px; border-radius: 8px; border: 1px solid #8886;
           background: #8881; cursor: pointer; margin-left: 6px; }}
 button:disabled {{ opacity: .4; cursor: default; }}
 .ctl {{ white-space: nowrap; }}
 input {{ font: inherit; width: 68px; padding: 6px 8px; border-radius: 8px;
          border: 1px solid #8886; background: transparent; color: inherit; }}
 pre {{ margin: 6px 0 0; font-size: 11.5px; color: #888; white-space: pre-wrap; }}
 .warn {{ border-radius: 8px; padding: 10px 12px; font-size: 13px; background: #f0ad4e22;
          border: 1px solid #f0ad4e55; margin-bottom: 14px; }}
</style></head><body><div class="wrap">
<h1>Dummy DAQ console</h1>
<div class="sub">stand-ins for exercising the elog chain · served by <b>{label}</b></div>
<div id="warn"></div><div id="rows"></div>
</div><script>
// Behind the portal this page is at /p/<name>/, and a sibling service is one
// path segment away — the browser is already authenticated to the portal, so it
// can drive all of them from here. Served directly there is no such prefix and
// only this instance is reachable.
const BASE = window.__PORTAL_BASE__ || "";
const PREFIX = BASE ? BASE.replace(/\/[^/]+$/, "") : null;   // "/p"
const baseFor = (p) => (p.self ? BASE : (PREFIX ? PREFIX + "/" + p.name : null));
const $ = (id) => document.getElementById(id);

async function draw() {{
  const peers = await fetch(BASE + "/api/peers").then((r) => r.json()).catch(() => []);
  const list = peers.length ? peers : [{{ name: "{name}", label: "{label}", role: "{role}", self: true }}];
  $("warn").innerHTML = PREFIX ? "" :
    '<div class="warn">Opened directly, so only <b>{label}</b> can be driven from here. ' +
    'Open it through the portal to control all of them.</div>';

  $("rows").innerHTML = list.map((p) => `
    <div class="row ${{p.self ? "self" : ""}}" id="row-${{p.name}}">
      <div>
        <div class="name">${{p.label}} <span class="role">${{p.role}}</span></div>
        <div class="state" id="st-${{p.name}}">…</div>
        <pre id="rd-${{p.name}}"></pre>
      </div>
      <div class="ctl">
        <input id="sec-${{p.name}}" type="number" min="0" step="5" value="30" title="seconds; 0 = open-ended">
        <button id="go-${{p.name}}">Start</button>
        <button id="halt-${{p.name}}">Stop</button>
      </div>
    </div>`).join("");

  for (const p of list) {{
    const b = baseFor(p);
    const go = $("go-" + p.name), halt = $("halt-" + p.name);
    if (!b) {{ go.disabled = halt.disabled = true; $("st-" + p.name).textContent = "portal only"; continue; }}
    go.onclick = async () => {{
      const s = parseFloat($("sec-" + p.name).value) || 0;
      await fetch(b + "/api/run/start?seconds=" + s, {{ method: "POST" }});
      poll();
    }};
    halt.onclick = async () => {{ await fetch(b + "/api/run/stop", {{ method: "POST" }}); poll(); }};
  }}
  window._list = list;
  poll();
}}

async function poll() {{
  for (const p of window._list || []) {{
    const b = baseFor(p);
    if (!b) continue;
    try {{
      const r = await fetch(b + "/api/status").then((x) => x.json());
      $("st-" + p.name).innerHTML =
        '<span class="dot" style="background:' + (r.active ? "#2f9e44" : "#999") + '"></span>'
        + (r.active ? "running" : "idle") + " · run " + (r.number || 0)
        + (r.remaining_s != null ? " · " + r.remaining_s.toFixed(0) + "s left" : "");
      $("rd-" + p.name).textContent = Object.entries(r.readings)
        .map(([k, v]) => k.padEnd(14) + v).join("   ");
      $("go-" + p.name).disabled = r.active;
      $("halt-" + p.name).disabled = !r.active;
    }} catch (e) {{ $("st-" + p.name).textContent = "unreachable"; }}
  }}
}}
draw(); setInterval(poll, 3000);
</script></body></html>"""


@app.get("/", response_class=HTMLResponse, tags=["ui"])
def index() -> str:
    return _PAGE.format(label=config.LABEL, role=config.ROLE, name=config.NAME)
