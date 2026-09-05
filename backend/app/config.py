"""What this stand-in pretends to be, and where it keeps its little state.

One codebase, three registrations: the role comes from the environment, so the
test bed mirrors the real topology (a main system, a named system, and a pull
service) without three copies of the same file to keep in step.
"""
from __future__ import annotations

import os
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent

#: main_system | system | service
#:   main_system — owns the experiment's run number; pushes Start/End
#:   system      — owns its OWN counter; pushes Start/End
#:   service     — owns nothing; answers when elog asks (pull)
ROLE = os.environ.get("DUMMY_ROLE", "service")
NAME = os.environ.get("DUMMY_NAME", "dummy")
LABEL = os.environ.get("DUMMY_LABEL", NAME)

#: Same rule the real services use: under the portal, state lives in the portal's
#: data dir for this service; standalone it sits beside the code.
_root, _svc = os.environ.get("PORTAL_DATA_ROOT"), os.environ.get("PORTAL_SERVICE")
STATE_ROOT = (Path(_root) / _svc) if (_root and _svc) else BACKEND_ROOT
STATE_DIR = Path(os.environ.get("DUMMY_STATE_DIR", STATE_ROOT / "data"))
CREDENTIALS = STATE_DIR / "elog_credentials.json"
RUNSTATE = STATE_DIR / "runstate.json"

IS_SYSTEM = ROLE in ("main_system", "system")
