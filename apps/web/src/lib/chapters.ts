import type { Chapter, Rule } from './types'

/** What the series form says; "tous" has no bound. */
export function ruleFrom(form: FormData): Rule {
  const bound = (name: string) => {
    const value = form.get(name)
    return form.get('scope') === 'range' && value ? Number(value) : null
  }
  return { enabled: form.has('enabled'), new: form.has('new'), from: bound('from'), to: bound('to') }
}

export function chapterLine(c: Chapter): string {
  const state = c.downloaded ? 'téléchargé' : c.removed ? 'supprimé' : c.wanted ? 'en attente' : 'non pris'
  return c.locked ? `${state} · dans la plage` : state
}

export function deletable(c: Chapter): boolean {
  return c.downloaded && !c.locked && !c.removed
}
