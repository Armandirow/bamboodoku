import { expect, test } from 'vitest'
import { next } from './poll'
import type { Status } from './types'

const data = { ready: true, suwayomi: false } as Status

test('a reply replaces what was shown', () => {
  expect(next({ status: null, offline: false }, { ready: false }).status).toEqual({ ready: false })
  expect(next({ status: { ready: false }, offline: false }, data).status).toBe(data)
})

test('a failed read keeps the last data and says so until one succeeds', () => {
  expect(next({ status: data, offline: false }, null)).toEqual({ status: data, offline: true })
  expect(next({ status: data, offline: true }, data).offline).toBe(false)
})
