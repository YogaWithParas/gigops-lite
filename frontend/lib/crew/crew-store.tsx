"use client"

// The crew screens' shared state, kept in the phone's browser for now.
//
// Real saving moves to a database in round 5. Until then the jobs live in
// localStorage, so a refresh keeps what the crew tapped, and "Reset demo"
// puts the sample day back.
//
// The demo clock: the sample data is set on Monday, December 14, 2026, starting
// at 10:15 AM. The demo clock starts there the first time you open the crew
// screens and then moves at real speed, so the running clocks tick as you watch.

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react"
import { jobs as sampleJobs } from "@/lib/services/sample-data"
import type { ActionResult } from "@/lib/services/job-actions"
import type { Job } from "@/lib/services/types"

const STORAGE_KEY = "gigops-crew-demo-v1"
export const DEMO_DAY = "2026-12-14"
const DEMO_START_MS = Date.parse("2026-12-14T10:15:00-07:00")

interface Saved {
  anchorRealMs: number // the real time when the demo clock read 10:15 AM
  crewMemberId: string
  jobs: Job[]
}

interface CrewStore {
  jobs: Job[]
  crewMemberId: string
  setCrewMemberId: (id: string) => void
  now: () => string // the demo clock, as an ISO string
  tick: number // changes every few seconds so running clocks re-render
  // Run a job action. Returns the refusal reason, or null when it worked.
  apply: (jobId: string, action: (job: Job, now: string) => ActionResult) => string | null
  resetDemo: () => void
}

const CrewStoreContext = createContext<CrewStore | undefined>(undefined)

function freshState(): Saved {
  return { anchorRealMs: Date.now(), crewMemberId: "crew-ravi", jobs: structuredClone(sampleJobs) }
}

export function CrewStoreProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<Saved>(freshState)
  const [loaded, setLoaded] = useState(false)
  const [tick, setTick] = useState(0)

  // Load what this phone saved before, if anything.
  useEffect(() => {
    try {
      const stored = window.localStorage.getItem(STORAGE_KEY)
      if (stored) {
        const parsed = JSON.parse(stored) as Saved
        if (Array.isArray(parsed.jobs) && typeof parsed.anchorRealMs === "number") setState(parsed)
      }
    } catch {
      // Broken storage: keep the fresh sample day.
    }
    setLoaded(true)
  }, [])

  useEffect(() => {
    if (loaded) window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state))
  }, [state, loaded])

  useEffect(() => {
    const timer = window.setInterval(() => setTick((value) => value + 1), 10_000)
    return () => window.clearInterval(timer)
  }, [])

  const now = useCallback(
    () => new Date(DEMO_START_MS + (Date.now() - state.anchorRealMs)).toISOString(),
    [state.anchorRealMs],
  )

  const apply = useCallback(
    (jobId: string, action: (job: Job, now: string) => ActionResult) => {
      const job = state.jobs.find((item) => item.id === jobId)
      if (!job) return "This job doesn't exist."
      const result = action(job, now())
      if (!result.ok) return result.reason
      setState((current) => ({
        ...current,
        jobs: current.jobs.map((item) => (item.id === jobId ? result.job : item)),
      }))
      return null
    },
    [state.jobs, now],
  )

  const value = useMemo<CrewStore>(
    () => ({
      jobs: state.jobs,
      crewMemberId: state.crewMemberId,
      setCrewMemberId: (id) => setState((current) => ({ ...current, crewMemberId: id })),
      now,
      tick,
      apply,
      resetDemo: () => setState(freshState()),
    }),
    [state, now, tick, apply],
  )

  return <CrewStoreContext.Provider value={value}>{children}</CrewStoreContext.Provider>
}

export function useCrewStore() {
  const context = useContext(CrewStoreContext)
  if (!context) throw new Error("useCrewStore must be used inside the crew pages")
  return context
}
