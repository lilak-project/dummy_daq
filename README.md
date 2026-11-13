# dummy_daq — stand-in DAQs for exercising the elog logging chain

One portal service playing several stand-in DAQs at once. Each role is a path
(`/api/<role>/…`) and registers in elog on its own, so the test bed has the
real experiment's topology — a main system and systems beside it — on one card.
The cast is `DUMMY_ROLES` (`key:kind:label[:rate]`, comma separated; `rate` is the
trigger rate in Hz the role wanders around, ±10 %); the default:

| role    | kind          | rate   | in elog                                     |
|---------|---------------|--------|---------------------------------------------|
| `alpha` | `main_system` | 500 Hz | owns the experiment's run; pushes Start/End |
| `beta`  | `system`      | 100 Hz | owns its own counter; pushes Start/End      |
| `gamma` | `system`      | 10 Hz  | owns its own counter; pushes Start/End      |

It holds no hardware and reads nothing real. Its numbers are invented but stable
within a run (seeded from the run number), so a log filed twice during one run
says the same thing twice — which is what makes a logbook test readable.

## The console

One page drives every role: a row each, with its state, run and readings, a
run length and Start / Stop.

The console is `frontend/` (React on the NEON kit, `../neon_ui`), built into
`frontend/dist` and served by the backend at `/`:

    cd frontend && npm install && npm run build

Each row takes a run length: a **timed run** closes itself, so a test can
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
