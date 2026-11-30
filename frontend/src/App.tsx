import { useCallback, useEffect, useState } from "react"
import { Brand, Choice, Empty, Hold, Panel, Readout, RunBar, RunLink, Screen, Spacer, StateDot, ThemeSwitch, TileGrid, type RunLinkView } from "@neon"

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
  const [link, setLink] = useState<RunLinkView | null>(null)
  const [linkError, setLinkError] = useState<string | null>(null)
  const [peers, setPeers] = useState<string[]>([])
  useEffect(() => { get<string[]>("/api/run/peers").then(setPeers).catch(() => undefined) }, [])

  const poll = useCallback(async (list: Role[]) => {
    const next: Record<string, Status | "down"> = {}
    await Promise.all(
      list.map(async (r) => {
        next[r.key] = await get<Status>(`/api/${r.key}/status`).catch(() => "down" as const)
      }),
    )
    setStatus(next)
    get<RunLinkView>("/api/run/link").then(setLink).catch(() => undefined)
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

  const attach = async (leader: string) => {
    const answer = await fetch(url(`/api/run/attach?leader=${encodeURIComponent(leader)}`), { method: "POST" }).catch(() => null)
    setLinkError(answer && !answer.ok ? ((await answer.json().catch(() => null))?.detail ?? `${answer.status}`) : null)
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
        // The kit grid: every box one width, a row's boxes one height, one column on a phone.
        <TileGrid columns={3} minWidth={420}>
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
          {/* The main role's run is the service's run: it is what attach follows and announces. */}
          <RunLink view={link} control error={linkError} onAttach={(name) => void attach(name)} onDetach={() => void attach("")} peers={peers} />
        </TileGrid>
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
  const down = status === "down"
  const s = down ? undefined : status
  const active = !!s?.active
  const r = s?.readings ?? {}
  const nextNumber = s?.next ?? (s?.number ?? 0) + 1

  /** `label` is RunBar's: "" for the next number, else the number typed. */
  const start = async (label: string) => {
    const n = Number(label)
    if (label !== "" && Number.isInteger(n) && n >= 1 && n !== nextNumber) await onNext(n)
    await onStart(timed ? seconds : 0)
  }


  return (
    <Panel
      title={
        <>
          {role.label} <span className="faint">DAQ{elog ? " · elog" : ""}</span>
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

        {/* The kit's run row: NEXT (press it to type a number), Start / Stop, and
            this rig's own run length beside the keys. */}
        <RunBar
          run={active ? String(s?.number ?? 0) : null}
          next={String(nextNumber)}
          control
          blocked={down ? "the role does not answer" : active ? "one run at a time — stop this one first" : null}
          onStart={(label) => void start(label)}
          onStop={onStop}
          extra={
            <>
              <Choice
                small
                value={timed ? "timed" : "open"}
                onChange={(v) => setTimed(v === "timed")}
                disabled={active}
                options={[
                  { value: "timed", label: "Timed" },
                  { value: "open", label: "Continuous" },
                ]}
              />
              <input
                className="neon-input num dd-secs"
                type="number"
                min={1}
                step={1}
                title="Run length, seconds"
                value={timed ? seconds : ""}
                placeholder="until Stop"
                disabled={active || !timed}
                onChange={(e) => setSeconds(Math.max(1, Number(e.target.value) || 1))}
              />
            </>
          }
        />
      </div>
    </Panel>
  )
}
