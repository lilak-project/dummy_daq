# dummy_daq — stand-in DAQs for exercising the elog logging chain

One codebase, three portal registrations. What each instance *is* comes from
`DUMMY_ROLE`, so the test bed mirrors the real experiment's topology without
three copies of a fake DAQ to keep in step:

| portal service   | `DUMMY_ROLE`  | in elog                                    |
|------------------|---------------|--------------------------------------------|
| `dummy_ganil`    | `main_system` | owns the experiment's run; pushes Start/End |
| `dummy_mte`      | `system`      | owns its own counter; pushes Start/End      |
| `dummy_compass`  | `system`      | owns its own counter; pushes Start/End      |

It holds no hardware and reads nothing real. Its numbers are invented but stable
within a run (seeded from the run number), so a log filed twice during one run
says the same thing twice — which is what makes a logbook test readable.

## The console

Open any of the three from the portal and you get one page driving all of them:
the browser is already authenticated to the portal, so a page served at
`/p/dummy_ganil/` can call `/p/dummy_mte/api/...` directly. Peers are discovered
from the portal's own manifests (any managed service whose start recipe sets
`DUMMY_ROLE`), so a fourth needs no code change.

Each row takes a number of seconds: a **timed run** closes itself, so a test can
be set going and left alone. The deadline lives in the run state on disk and a
polling thread enforces it — a restart mid-run still closes the run, where a
lost Timer would leave it open for ever.

## The elog contract

`POST /api/elog`, switched on the envelope — the same wire contract the real
services implement, which is the point:

    {"event": "elog_handshake"}    -> name, and for a pull service its log_fields
    {"event": "elog_credentials"}  -> the token elog issues a system, stored
    {format_id, mode, run_number}  -> a data request, answered from held state
                                      (elog gives a webhook 5 seconds)
