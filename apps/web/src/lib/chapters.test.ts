import { expect, test } from 'vitest'
import { chapterLine, deletable, ruleFrom } from './chapters'
import type { Chapter } from './types'

function form(values: Record<string, string>): FormData {
  const data = new FormData()
  for (const [name, value] of Object.entries(values)) data.set(name, value)
  return data
}

const chapter = (changes: Partial<Chapter>): Chapter => ({
  id: 1,
  number: 1,
  name: '1',
  downloaded: false,
  wanted: false,
  locked: false,
  removed: false,
  ...changes,
})

test('"tous" sends no bound', () => {
  expect(ruleFrom(form({ enabled: 'on', new: 'on', scope: 'all', from: '5', to: '9' }))).toEqual({
    enabled: true,
    new: true,
    from: null,
    to: null,
  })
})

test('a range may have no end', () => {
  expect(ruleFrom(form({ enabled: 'on', new: 'on', scope: 'range', from: '50', to: '' }))).toEqual({
    enabled: true,
    new: true,
    from: 50,
    to: null,
  })
})

test('unchecked switches are off', () => {
  expect(ruleFrom(form({ scope: 'all' }))).toEqual({ enabled: false, new: false, from: null, to: null })
})

test('a chapter says where it stands', () => {
  expect(chapterLine(chapter({ downloaded: true }))).toBe('téléchargé')
  expect(chapterLine(chapter({ wanted: true }))).toBe('en attente')
  expect(chapterLine(chapter({ removed: true }))).toBe('supprimé')
  expect(chapterLine(chapter({}))).toBe('non pris')
  expect(chapterLine(chapter({ downloaded: true, locked: true }))).toBe('téléchargé · dans la plage')
})

test('only a downloaded chapter outside the range can be deleted', () => {
  expect(deletable(chapter({ downloaded: true }))).toBe(true)
  expect(deletable(chapter({ downloaded: true, locked: true }))).toBe(false)
  // deleted once, then downloaded again by hand
  expect(deletable(chapter({ downloaded: true, removed: true }))).toBe(true)
  expect(deletable(chapter({}))).toBe(false)
})
