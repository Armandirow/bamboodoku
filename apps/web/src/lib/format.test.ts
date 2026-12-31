import { expect, test } from 'vitest'
import { keyed, moment, saved, size, stateLine } from './format'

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

test('only a rejected value is called refused', () => {
  expect(saved(200)).toBe('✓ Enregistré')
  expect(saved(400)).toBe('✕ Valeur refusée')
  expect(saved(502)).toBe('✕ Pas enregistré')
  expect(saved(null)).toBe('✕ Pas enregistré')
})
