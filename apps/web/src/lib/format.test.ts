import { expect, test } from 'vitest'
import { failures, keyed, moment, refusal, size, stateLine } from './format'

const now = new Date(2026, 11, 31, 12, 0).getTime() / 1000

test('sizes switch from Mo to Go', () => {
  expect(size(512_000_000)).toBe('512 Mo')
  expect(size(2_000_000_000)).toBe('2,0 Go')
})

test('a moment gives the day, the hour and the wait', () => {
  expect(moment(now + 540, now)).toBe("aujourd'hui à 12:09 (dans 10 min)")
  expect(moment(now + 86400, now)).toBe('demain à 12:00 (dans 24 h 01 min)')
  expect(moment(now + 3 * 86400, now)).toBe('le 03/01 à 12:00 (dans 72 h 01 min)')
})

test('the state is put into words', () => {
  expect(stateLine({ code: 'done', at: null }, now)).toEqual({ colour: 'good', text: 'Tout est téléchargé' })
  expect(stateLine({ code: 'next', at: now + 75 }, now).text).toBe('Prochain dans 1 min 15 s')
  expect(stateLine({ code: 'next', at: 0 }, now).text).toBe('Prochain dans 0 min 0 s')
  expect(stateLine({ code: 'disk_full', at: null }, now).colour).toBe('bad')
})

test('two identical names still get distinct keys', () => {
  expect(keyed(['a', 'b', 'a'], (v) => v).map(([key]) => key)).toEqual(['a#0', 'b#0', 'a#1'])
})

test('a refusal says what to do about it', () => {
  expect(refusal(200)).toBe('')
  expect(refusal(409)).toContain('dans la plage')
  expect(refusal(400)).toContain('refusée')
  // it may have been done: never claim the opposite
  expect(refusal(null)).toContain('Vérifie')
  expect(refusal(504)).toContain('Vérifie')
})

test('failures of one series for one reason are told once, latest first', () => {
  const at = (at: number, manga: number, chapter: string, reason = '403') => ({ at, manga, title: `S${manga}`, chapter, reason })
  expect(failures([at(9, 1, 'c3'), at(8, 2, 'c1'), at(7, 1, 'c2'), at(6, 1, 'c3'), at(5, 1, 'c1', 'vide')])).toEqual([
    { at: 9, manga: 1, title: 'S1', reason: '403', count: 3, chapters: ['c3', 'c2'] },
    { at: 8, manga: 2, title: 'S2', reason: '403', count: 1, chapters: ['c1'] },
    { at: 5, manga: 1, title: 'S1', reason: 'vide', count: 1, chapters: ['c1'] },
  ])
})
