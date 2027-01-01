import type { Failure, State } from './types'

const DAY = 24 * 3600

const two = (n: number) => String(n).padStart(2, '0')

export function size(bytes: number): string {
  if (bytes < 1e9) return `${Math.floor(bytes / 1e6)} Mo`
  return `${(bytes / 1e9).toFixed(1).replace('.', ',')} Go`
}

/** "31/12" */
export function day(at: number): string {
  const date = new Date(at * 1000)
  return `${two(date.getDate())}/${two(date.getMonth() + 1)}`
}

/** "14:05" */
export function clock(at: number): string {
  const date = new Date(at * 1000)
  return `${two(date.getHours())}:${two(date.getMinutes())}`
}

/** "aujourd'hui à 14:05 (dans 2 h 10 min)" */
export function moment(at: number, now: number): string {
  let when = day(at)
  if (when === day(now)) when = "aujourd'hui"
  else if (when === day(now + DAY)) when = 'demain'
  else when = `le ${when}`
  const total = Math.floor(Math.floor(Math.max(0, at - now)) / 60) + 1
  const hours = Math.floor(total / 60)
  const wait = hours ? `${hours} h ${two(total % 60)} min` : `${total} min`
  return `${when} à ${clock(at)} (dans ${wait})`
}

export function stateLine(state: State, now: number): { colour: 'good' | 'warn' | 'bad' | 'blue'; text: string } {
  const at = state.at ?? 0
  switch (state.code) {
    case 'disk_full':
      return { colour: 'bad', text: 'Arrêté : disque presque plein' }
    case 'forced':
      return { colour: 'blue', text: 'Téléchargements forcés en premier' }
    case 'downloading':
      return { colour: 'blue', text: 'Téléchargement en cours' }
    case 'retry':
      return { colour: 'warn', text: `En pause après un échec, reprise ${moment(at, now)}` }
    case 'daily_cap':
      return { colour: 'warn', text: 'Limite du jour atteinte' }
    case 'held':
      return { colour: 'warn', text: `En attente, reprise ${moment(at, now)}` }
    case 'done':
      return { colour: 'good', text: 'Tout est téléchargé' }
    case 'next': {
      const wait = Math.max(0, Math.floor(at - now))
      return { colour: 'good', text: `Prochain dans ${Math.floor(wait / 60)} min ${wait % 60} s` }
    }
  }
}

/** Pairs each item with a key that stays unique when two names are equal. */
export function keyed<T>(list: T[], name: (item: T) => string): [string, T][] {
  const seen = new Map<string, number>()
  return list.map((item) => {
    const base = name(item)
    const count = seen.get(base) ?? 0
    seen.set(base, count + 1)
    return [`${base}#${count}`, item]
  })
}

/** What to say when a change did not go through; `status` is null when nothing answered. */
export function refusal(status: number | null): string {
  if (status === 200) return ''
  if (status === 400) return 'Valeur refusée. Rien n\'a changé.'
  if (status === 409) return 'Un de ces chapitres est maintenant dans la plage. Rien n\'a été supprimé.'
  return 'Le serveur n\'a pas confirmé. Vérifie ce qui est affiché avant de réessayer.'
}

export type Failures = Omit<Failure, 'chapter'> & { count: number; chapters: string[] }

/** One entry per series and reason; `errors` comes newest first. */
export function failures(errors: Failure[]): Failures[] {
  const found = new Map<string, Failures>()
  for (const { chapter, ...error } of errors) {
    const key = `${error.manga}/${error.title}/${error.reason}`
    const entry = found.get(key) ?? { ...error, count: 0, chapters: [] }
    entry.count++
    if (!entry.chapters.includes(chapter)) entry.chapters.push(chapter)
    found.set(key, entry)
  }
  return [...found.values()]
}
