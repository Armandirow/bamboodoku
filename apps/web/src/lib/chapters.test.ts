import { expect, test } from 'vitest'
import { bound, group, inRange, kinds, ordered, runs, ruleText, spans } from './chapters'
import type { Chapter, Rule, Series } from './types'

const rule = (changes: Partial<Rule> = {}): Rule => ({ enabled: true, from: null, to: null, new: true, ...changes })

const chapter = (number: number, changes: Partial<Chapter> = {}): Chapter => ({
  id: number,
  number,
  name: `Chapter ${number}`,
  downloaded: false,
  wanted: false,
  locked: false,
  removed: false,
  ...changes,
})

const series = (changes: Partial<Series>): Series => ({
  id: 1, title: 'A', downloaded: 1, total: 2, remaining: 1, held_until: null, cause: null, days_left: 1, source: 'S', ...rule(), ...changes,
})

test('a range includes both ends, and leaves out chapters without a number', () => {
  const r = rule({ from: 2, to: 3 })
  expect([-1, 1, 2, 3, 3.5].map((n) => inRange(r, n))).toEqual([false, false, true, true, false])
  expect(inRange(rule(), -1)).toBe(true)
  expect(inRange(rule({ enabled: false }), 2)).toBe(false)
})

test('chapters are sorted by where they stand', () => {
  const list = [
    chapter(1, { downloaded: true }),
    chapter(2, { downloaded: true, locked: true }),
    chapter(3, { wanted: true, locked: true }),
    chapter(4, { removed: true }),
    chapter(5),
    chapter(6, { downloaded: true, removed: true }),
  ]
  expect(kinds(list)).toEqual(['out', 'kept', 'wait', 'gone', 'none', 'out'])
})

test('a range being typed shows what saving it would do', () => {
  const list = [chapter(1, { downloaded: true, locked: true }), chapter(2, { removed: true }), chapter(3, { wanted: true })]
  expect(kinds(list, rule({ from: 2, to: 2 }))).toEqual(['out', 'wait', 'none'])
})

test('chapters without a number come last', () => {
  expect(ordered([chapter(-1), chapter(3), chapter(1)]).map((c) => c.number)).toEqual([1, 3, -1])
})

test('neighbours of the same kind make one run', () => {
  expect(runs(['out', 'out', 'wait', 'out'])).toEqual([
    { kind: 'out', count: 2 },
    { kind: 'wait', count: 1 },
    { kind: 'out', count: 1 },
  ])
})

test('spans name the chapters, holes included, and stay short', () => {
  const all = [1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => chapter(n))
  const pick = (...numbers: number[]) => spans(all, new Set(numbers))
  expect(pick(1, 2, 3)).toBe('1 à 3')
  expect(pick(1, 2, 4, 6)).toBe('1 à 2, 4, 6')
  expect(pick(1, 3, 5, 7, 9)).toBe('1, 3, 5 et 2 autres')
  expect(spans([chapter(-1, { name: 'Bonus' })], new Set([-1]))).toBe('Bonus')
})

test('a rule is put into words', () => {
  expect(ruleText(rule())).toBe('tous')
  expect(ruleText(rule({ from: 700 }))).toBe('dès le 700')
  expect(ruleText(rule({ to: 50 }))).toBe("jusqu'au 50")
  expect(ruleText(rule({ from: 5, to: 9 }))).toBe('5 à 9')
  expect(ruleText(rule({ enabled: false, new: false }))).toBe('coupée')
  expect(ruleText(rule({ enabled: false }))).toBe('nouveaux seulement')
})

test('a disabled series is never announced as paused or running', () => {
  expect(group(series({ enabled: false, new: false, held_until: 5 }))).toBe('Coupées')
  expect(group(series({ held_until: 5 }))).toBe('En pause')
  expect(group(series({ held_until: 5, remaining: 0 }))).toBe('Complètes')
  expect(group(series({ enabled: false, remaining: 0 }))).toBe('Complètes')
  expect(group(series({}))).toBe('En cours')
  expect(group(series({ remaining: 0 }))).toBe('Complètes')
})

test('a bound accepts a comma, an empty field, and nothing else', () => {
  expect([bound(' 12,5 '), bound(''), bound('abc'), bound('-3')]).toEqual([12.5, null, undefined, undefined])
})
