import type { Chapter, Rule, Series } from './types'

/** Same rule as the server's `in_range`. */
export function inRange(rule: Rule, number: number): boolean {
  if (!rule.enabled) return false
  if (rule.from === null && rule.to === null) return true
  return number >= (rule.from ?? 0) && (rule.to === null || number <= rule.to)
}

/** out: downloaded, can be deleted. kept: downloaded, held by the range. */
export type Kind = 'out' | 'kept' | 'wait' | 'gone' | 'none'

export const KINDS: Record<Kind, string> = {
  out: 'Téléchargés, hors plage',
  kept: 'Téléchargés, protégés par la plage',
  wait: 'À télécharger',
  gone: 'Supprimés',
  none: 'Non pris',
}

/** Where each chapter stands now, or would stand once `draft` is saved. */
export function kinds(chapters: Chapter[], draft?: Rule): Kind[] {
  return chapters.map((c) => {
    const locked = draft ? inRange(draft, c.number) : c.locked
    if (c.downloaded) return locked ? 'kept' : 'out'
    if (draft ? locked : c.wanted) return 'wait'
    return c.removed ? 'gone' : 'none'
  })
}

/** By number; chapters without one come last. */
export function ordered(chapters: Chapter[]): Chapter[] {
  const rank = (c: Chapter) => (c.number < 0 ? Infinity : c.number)
  return [...chapters].sort((a, b) => (rank(a) === rank(b) ? 0 : rank(a) - rank(b)))
}

export function runs(list: Kind[]): { kind: Kind; count: number }[] {
  const result: { kind: Kind; count: number }[] = []
  for (const kind of list) {
    const last = result.at(-1)
    if (last?.kind === kind) last.count++
    else result.push({ kind, count: 1 })
  }
  return result
}

export const label = (c: Chapter): string => (c.number < 0 ? c.name : String(c.number).replace('.', ','))

/** "1 à 12, 15, 20 à 31 et 4 autres" for the chapters of `ids`, among all of them in order. */
export function spans(all: Chapter[], ids: Set<number>): string {
  const found: [Chapter, Chapter][] = []
  let inside = false
  for (const c of all) {
    if (!ids.has(c.id)) inside = false
    else if (inside && c.number >= 0) found[found.length - 1][1] = c
    else {
      found.push([c, c])
      inside = true
    }
  }
  const text = found.slice(0, 3).map(([a, b]) => (label(a) === label(b) ? label(a) : `${label(a)} à ${label(b)}`))
  const more = found.length - text.length
  return text.join(', ') + (more ? ` et ${more} ${more > 1 ? 'autres' : 'autre'}` : '')
}

export function ruleText(rule: Rule): string {
  if (!rule.enabled) return rule.new ? 'nouveaux seulement' : 'coupée'
  const [from, to] = [rule.from, rule.to].map((n) => (n === null ? null : String(n).replace('.', ',')))
  if (from === null) return to === null ? 'tous' : `jusqu'au ${to}`
  return to === null ? `dès le ${from}` : `${from} à ${to}`
}

export const GROUPS = ['En cours', 'En pause', 'Complètes', 'Coupées'] as const
export type Group = (typeof GROUPS)[number]

export function group(s: Series): Group {
  if (!s.enabled && !s.new) return 'Coupées'
  if (s.held_until !== null && (s.remaining || !s.total)) return 'En pause'
  return s.remaining ? 'En cours' : 'Complètes'
}

/** A typed bound: null when empty, undefined when it is not a chapter number. */
export function bound(text: string): number | null | undefined {
  const clean = text.trim().replace(',', '.')
  if (!clean) return null
  return /^\d+(\.\d+)?$/.test(clean) ? Number(clean) : undefined
}

export const plural = (n: number, word: string): string => `${n} ${word}${n > 1 ? 's' : ''}`
