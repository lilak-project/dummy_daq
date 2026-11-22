import { useCallback, useEffect, useRef, useState } from "react"
import { Brand, Choice, Command, Empty, Hold, Panel, Readout, Screen, Spacer, StateDot, ThemeSwitch } from "@neon"

import { url } from "./portal-base"

interface Role {
  key: string
  label: string
  kind: string
}

interface Status {
  active?: boolean
  number?: number
  /** Set ahead from this page: the number the next run takes. */
  next?: number
  remaining_s: number | null
  readings: Record<string, string | number>
}

interface Health {
  roles: { key: string; elog_registered: boolean }[]
}

const POLL_MS = 2000

const get = <T,>(path: string): Promise<T> =>
  fetch(url(path)).then((r) => {
    if (!r.ok) throw new Error(`${r.status}`)
    return r.json() as Promise<T>
  })

/**
 * The stand-in DAQs, one box each. A timed run closes itself, so an elog test
 * can be set going and left alone.
 */
export default function App() {
  const [roles, setRoles] = useState<Role[] | null>(null)
  const [status, setStatus] = useState<Record<string, Status | "down">>({})
  const [elog, setElog] = useState<Record<string, boolean>>({})
  const [live, setLive] = useState(true)

  const poll = useCallback(async (list: Role[]) => {
    const next: Record<string, Status | "down"> = {}
    await Promise.all(
      list.map(async (r) => {
        next[r.key] = await get<Status>(`/api/${r.key}/status`).catch(() => "down" as const)
      }),
    )
    setStatus(next)
    try {
      const health = await get<Health>("/api/health")
      setElog(Object.fromEntries(health.roles.map((r) => [r.key, r.elog_registered])))
      setLive(true)
    } catch {
      setLive(false)
    }
  }, [])

  useEffect(() => {
    let timer: number | undefined
    get<Role[]>("/api/roles")
      .then((list) => {
        setRoles(list)
        void poll(list)
        timer = window.setInterval(() => void poll(list), POLL_MS)
      })
      .catch(() => {
        setRoles([])
        setLive(false)
      })
    return () => window.clearInterval(timer)
  }, [poll])

  const running = Object.values(status).filter((s) => s !== "down" && s.active).length

  const act = async (path: string) => {
    await fetch(url(path), { method: "POST" }).catch(() => undefined)
    if (roles) void poll(roles)
  }

  return (
    <Screen
      top={
        <>
          <Brand name="Dummy DAQ" />
                    <Spacer />
          {/* One dot, every wording it can take reserved: nothing beside it moves. */}
          <StateDot
            tone={!live ? "warn" : running ? "ok" : "idle"}
            reserve={["all idle", `${roles?.length ?? 9} running`, "reconnecting"]}
          >
            {!live ? "reconnecting" : running ? `${running} running` : "all idle"}
          </StateDot>
          <ThemeSwitch />
        </>
      }
    >
      {roles === null ? (
        <Empty>Reading…</Empty>
      ) : roles.length === 0 ? (
        <Empty>No roles configured (DUMMY_ROLES).</Empty>
      ) : (
        <div className="dd-grid">
          {roles.map((role) => (
            <RoleCard
              key={role.key}
              role={role}
              status={status[role.key]}
              elog={elog[role.key]}
              onStart={(seconds) => act(`/api/${role.key}/run/start?seconds=${seconds}`)}
              onNext={(number) => act(`/api/${role.key}/run/next?number=${number}`)}
              onStop={() => void act(`/api/${role.key}/run/stop`)}
            />
          ))}
        </div>
      )}
    </Screen>
  )
}

function RoleCard({
  role,
  status,
  elog,
  onStart,
  onNext,
  onStop,
}: {
  role: Role
  status: Status | "down" | undefined
  elog: boolean | undefined
  onStart: (seconds: number) => Promise<void>
  onNext: (number: number) => Promise<void>
  onStop: () => void
}) {
  const [timed, setTimed] = useState(true)
  const [seconds, setSeconds] = useState(30)
  /** The NEXT number being edited; null while it is shown as a tag. */
  const [editing, setEditing] = useState<string | null>(null)
  /** Opened once: from then on closing plays the roll back (not on first paint). */
  const [touched, setTouched] = useState(false)
  const field = useRef<HTMLInputElement>(null)
  const down = status === "down"
  const s = down ? undefined : status
  const active = !!s?.active
  const r = s?.readings ?? {}
  const nextNumber = s?.next ?? (s?.number ?? 0) + 1

  const set = async () => {
    const n = Number(editing)
    if (editing !== null && Number.isInteger(n) && n >= 1 && n !== nextNumber) await onNext(n)
    setEditing(null)
  }
  // Start with the box still open counts as pressing Set first.
  const start = async () => {
    if (editing !== null) await set()
    await onStart(timed ? seconds : 0)
  }

  return (
    <Panel
      title={
        <>
          {role.label} <span className="faint">DAQ{elog ? " · elog" : ""}</span>{" "}
          {/* The run number in its circle. Press it (between runs) and the
              circle rolls left over NEXT, stops, opens out into the field, and
              Set springs out on the right; Set (or Enter) plays it back. All of
              it inside one fixed box, so nothing around it moves (rule 5) --
              and RUN / NEXT keep the circle in one place, so Start moves nothing. */}
          <span className={["dd-run", editing !== null && "editing", touched && "touched"].filter(Boolean).join(" ")}>
            <span className={active ? "neon-fixed on" : "neon-fixed"}>
              <span className="neon-fixed-label">{active || down ? "RUN" : "NEXT"}</span>
              <button
                type="button"
                className="num dd-ball"
                title={active || down ? undefined : "Change the next run's number"}
                disabled={active || down || editing !== null}
                onClick={() => {
                  setTouched(true)
                  setEditing(String(nextNumber))
                  window.setTimeout(() => field.current?.select(), 650)
                }}
              >
                {active || down ? (s?.number ?? 0) : nextNumber}
              </button>
            </span>
            <input
              ref={field}
              className="neon-input num dd-runfield"
              type="number"
              min={1}
              inert={editing === null}
              value={editing ?? String(nextNumber)}
              onChange={(e) => setEditing(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void set()
                if (e.key === "Escape") setEditing(null)
              }}
            />
            <span className="dd-set" inert={editing === null}>
              <Command small onRun={() => void set()}>
                Set
              </Command>
            </span>
          </span>
        </>
      }
      actions={
        <StateDot tone={down ? "alarm" : active ? "ok" : "idle"} reserve={["running", "idle", "down"]}>
          {down ? "down" : active ? "running" : "idle"}
        </StateDot>
      }
    >
      <div className="dd-stack">
        <div className="dd-nums">
          {/* Both numbers in trays, so their labels and figures line up; the
              run clock is yellow while it runs, beside the blue rate. */}
          <Readout
            tray={active ? "sun" : true}
            tone="idle"
            label="Elapsed"
            // Room for the widest it gets (rule 5), and not a digit more.
            value={
              <Hold reserve={["8888.8"]}>
                {r.elapsed_s ?? 0}
              </Hold>
            }
            unit="s"
          />
          <Readout
            tray
            tone={down ? "alarm" : active ? "ok" : "idle"}
            label="Trigger rate"
            value={<Hold reserve={["888.8"]}>{typeof r.trigger_rate === "number" ? r.trigger_rate.toFixed(1) : "—"}</Hold>}
            unit="trigger/s"
          />
        </div>

        <div className="dd-form">
          <label className="dd-field">
            <span className="faint">Run length</span>
            <Choice
              value={timed ? "timed" : "open"}
              onChange={(v) => setTimed(v === "timed")}
              disabled={active}
              options={[
                { value: "timed", label: "Timed" },
                { value: "open", label: "Continuous" },
              ]}
            />
          </label>
          <label className="dd-field">
            <span className="faint">Seconds</span>
            <input
              className="neon-input num"
              type="number"
              min={1}
              step={1}
              value={timed ? seconds : ""}
              placeholder="until Stop"
              disabled={active || !timed}
              onChange={(e) => setSeconds(Math.max(1, Number(e.target.value) || 1))}
            />
          </label>
        </div>

        <div className="dd-keys">
          <Command primary disabled={down || active} onRun={() => void start()}>
            Start
          </Command>
          <Command danger disabled={down || !active} onRun={onStop}>
            Stop
          </Command>
        </div>
      </div>
    </Panel>
  )
}
