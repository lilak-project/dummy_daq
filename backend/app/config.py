"""What this stand-in pretends to be, and where each role keeps its state.

ONE portal service, several roles. It began as three registrations of one
codebase, which meant three cards on the home screen for what is really one test
rig. The roles still register in elog SEPARATELY — a main system, a named system
and another named system are the topology under test — but they are reached by
path on one service (`/api/<role>/elog`) instead of by three ports.
"""
from __future__ import annotations

import os
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent

#: `<role>:<kind>:<label>[:<trigger rate Hz>]` entries, comma separated. Roles are configuration so a
#: bench with a different cast — no MTE, say — needs no code change.
#:   main_system — owns the experiment's run number; pushes Start/End
#:   system      — owns its OWN counter; pushes Start/End
#:   service     — owns nothing; answers when elog asks (pull)
_SPEC = os.environ.get(
    "DUMMY_ROLES",
    "alpha:main_system:Alpha:500,"
    "beta:system:Beta:100,"
    "gamma:system:Gamma:10",
)

LABEL = os.environ.get("DUMMY_LABEL", "Dummy DAQ")
#: Our portal name, as other services address us (portal://<SERVICE>/...).
SERVICE = os.environ.get("PORTAL_SERVICE", "dummy_daq")

#: Same rule the real services use: under the portal, state lives in the portal's
#: data dir for this service; standalone it sits beside the code.
_root, _svc = os.environ.get("PORTAL_DATA_ROOT"), os.environ.get("PORTAL_SERVICE")
STATE_ROOT = (Path(_root) / _svc) if (_root and _svc) else BACKEND_ROOT
STATE_DIR = Path(os.environ.get("DUMMY_STATE_DIR", STATE_ROOT / "data"))


class Role:
    """One stand-in DAQ. Its state is its own directory, so two roles cannot
    tread on each other's run counter or credentials."""

    def __init__(self, key: str, kind: str, label: str, rate: float = 1000.0) -> None:
        self.key, self.kind, self.label, self.rate = key, kind, label, rate

    @property
    def is_system(self) -> bool:
        return self.kind in ("main_system", "system")

    @property
    def dir(self) -> Path:
        return STATE_DIR / self.key

    @property
    def credentials(self) -> Path:
        return self.dir / "elog_credentials.json"

    @property
    def runstate(self) -> Path:
        return self.dir / "runstate.json"


def _parse(spec: str) -> "dict[str, Role]":
    out: dict[str, Role] = {}
    for item in spec.split(","):
        parts = [p.strip() for p in item.split(":")]
        if len(parts) < 2 or not parts[0]:
            continue
        key, kind = parts[0], parts[1]
        label = parts[2] if len(parts) > 2 and parts[2] else key
        rate = float(parts[3]) if len(parts) > 3 and parts[3] else 1000.0
        out[key] = Role(key, kind, label, rate)
    return out


ROLES = _parse(_SPEC)
