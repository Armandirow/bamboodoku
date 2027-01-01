export type Code = 'disk_full' | 'forced' | 'downloading' | 'retry' | 'daily_cap' | 'held' | 'done' | 'next'

export type State = { code: Code; at: number | null }

export type Item = { manga: number; title: string; chapter: string; progress: number; failed: boolean }

export type Totals = {
  today_ok: number
  today_failed: number
  week_failed: number
  total_ok: number
  total_failed: number
  used: number
  disk: number
  free: number
  min_free_gb: number
}

export type Upcoming = { manga: number; title: string; chapter: string; more: number }

export type Series = {
  id: number
  title: string
  downloaded: number
  total: number
  remaining: number
  held_until: number | null
  cause: { chapter: string; reason: string } | null
  days_left: number | null
  source: string
} & Rule

/** `from` and `to` are chapter numbers; both null means every chapter. */
export type Rule = { enabled: boolean; from: number | null; to: number | null; new: boolean }

export type Chapter = {
  id: number
  number: number
  name: string
  downloaded: boolean
  wanted: boolean
  locked: boolean
  removed: boolean
}

export type Detail = { rule: Rule; chapters: Chapter[] }

export type Day = { date: string; ok: number; failed: number }

export type Failure = { at: number; manga: number | null; title: string; chapter: string; reason: string }

export type Setting = { value: number; min: number; max: number }

export type Settings = Record<'daily_cap' | 'delay' | 'min_delay' | 'min_free_gb', Setting>

export type Pace = { daily_cap: number; delay: number; min_delay: number }

/** `own` is null when the source follows the shared settings. */
export type Source = {
  id: string
  name: string
  state: State
  sent: number
  daily_cap: number
  pace: number
  own: Pace | null
}

export type Live = {
  ready: true
  suwayomi: true
  now: number
  updated: number
  state: State
  totals: Totals
  sources: Source[]
  current: Item[]
  forced: Item[]
  upcoming: Upcoming[]
  series: Series[]
  days: Day[]
  errors: Failure[]
  settings: Settings
}

export type Status = { ready: false } | { ready: true; suwayomi: false } | Live
