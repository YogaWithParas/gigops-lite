"use client"

// The demo's shared state (leads, quotes and jobs), kept in the browser for now.
//
// Real saving moves to a database in round 5. Until then everything lives in
// localStorage, so a refresh keeps what was tapped, and "Reset demo" puts the
// sample day back. One store serves the owner's screens, the crew's screens
// and the customer's quote link, so a quote the customer approves shows up
// straight away as a booked job on the crew's Today list.
//
// The demo clock: the sample data is set on Monday, December 14, 2026, starting
// at 10:15 AM. The demo clock starts there the first time you open the crew
// screens and then moves at real speed, so the running clocks tick as you watch.

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react"
import { jobs as sampleJobs, leads as sampleLeads, quotes as sampleQuotes } from "@/lib/services/sample-data"
import type { ActionResult } from "@/lib/services/job-actions"
import type { Job, Lead, Quote } from "@/lib/services/types"

const STORAGE_KEY = "gigops-demo-v2"
export const DEMO_DAY = "2026-12-14"
const DEMO_START_MS = Date.parse("2026-12-14T10:15:00-07:00")

interface Saved {
  anchorRealMs: number // the real time when the demo clock read 10:15 AM
  crewMemberId: string
  leads: Lead[]
  quotes: Quote[]
  jobs: Job[]
}

export interface DemoData {
  leads: Lead[]
  quotes: Quote[]
  jobs: Job[]
}

export type DemoChange = { ok: true; data: Partial<DemoData> } | { ok: false; reason: string }

interface DemoStore {
  leads: Lead[]
  quotes: Quote[]
  jobs: Job[]
  crewMemberId: string
  setCrewMemberId: (id: string) => void
  now: () => string // the demo clock, as an ISO string
  tick: number // changes every few seconds so running clocks re-render
  // Run a job action. Returns the refusal reason, or null when it worked.
  apply: (jobId: string, action: (job: Job, now: string) => ActionResult) => string | null
  // Run a change to leads, quotes or jobs. Returns the refusal reason, or null.
  change: (action: (data: DemoData, now: string) => DemoChange) => string | null
  resetDemo: () => void
}

const DemoStoreContext = createContext<DemoStore | undefined>(undefined)

function freshState(): Saved {
  return {
    anchorRealMs: Date.now(),
    crewMemberId: "crew-ravi",
    leads: structuredClone(sampleLeads),
    quotes: structuredClone(sampleQuotes),
    jobs: structuredClone(sampleJobs),
  }
}

export function DemoStoreProvider({ children }: { children: React.ReactNode }) {
  const [state, setState] = useState<Saved>(freshState)
  const [loaded, setLoaded] = useState(false)
  const [tick, setTick] = useState(0)

  // Load what this phone saved before, if anything.
  useEffect(() => {
    try {
      const stored = window.localStorage.getItem(STORAGE_KEY)
      if (stored) {
        const parsed = JSON.parse(stored) as Saved
        if (Array.isArray(parsed.jobs) && Array.isArray(parsed.leads) && Array.isArray(parsed.quotes) && typeof parsed.anchorRealMs === "number") {
          setState(parsed)
        }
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

  const change = useCallback(
    (action: (data: DemoData, now: string) => DemoChange) => {
      const result = action({ leads: state.leads, quotes: state.quotes, jobs: state.jobs }, now())
      if (!result.ok) return result.reason
      setState((current) => ({ ...current, ...result.data }))
      return null
    },
    [state.leads, state.quotes, state.jobs, now],
  )

  const value = useMemo<DemoStore>(
    () => ({
      leads: state.leads,
      quotes: state.quotes,
      jobs: state.jobs,
      crewMemberId: state.crewMemberId,
      setCrewMemberId: (id) => setState((current) => ({ ...current, crewMemberId: id })),
      now,
      tick,
      apply,
      change,
      resetDemo: () => setState(freshState()),
    }),
    [state, now, tick, apply, change],
  )

  return <DemoStoreContext.Provider value={value}>{children}</DemoStoreContext.Provider>
}

export function useDemoStore() {
  const context = useContext(DemoStoreContext)
  if (!context) throw new Error("useDemoStore must be used inside DemoStoreProvider")
  return context
}
