export type Tab = 'series' | 'activite' | 'reglages'

/** Kept in the address, so the phone's back button leaves a series and not the page. */
export function route(hash: string): { tab: Tab; id: number | null } {
  const name = hash.slice(1)
  if (name === 'activite' || name === 'reglages') return { tab: name, id: null }
  const match = /^serie-(\d+)$/.exec(name)
  return { tab: 'series', id: match ? Number(match[1]) : null }
}
