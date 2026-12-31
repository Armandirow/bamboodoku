import { expect, test } from 'vitest'
import { next } from './poll'
import type { Status } from './types'

const down = { ready: true, suwayomi: false } as Status
const full = { ready: true, suwayomi: true, now: 1 } as Status

test('a reply replaces what was shown', () => {
  expect(next({ status: null, trouble: '' }, { ready: false }).status).toEqual({ ready: false })
  expect(next({ status: { ready: false }, trouble: '' }, down)).toEqual({ status: down, trouble: '' })
  expect(next({ status: down, trouble: 'offline' }, full)).toEqual({ status: full, trouble: '' })
})

test('the last full data stays through any trouble, which is named', () => {
  const shown = { status: full, trouble: '' as const }
  expect(next(shown, null)).toEqual({ status: full, trouble: 'offline' })
  expect(next(shown, down)).toEqual({ status: full, trouble: 'suwayomi' })
  expect(next(shown, { ready: false })).toEqual({ status: full, trouble: 'starting' })
})
