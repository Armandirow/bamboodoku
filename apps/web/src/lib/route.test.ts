import { expect, test } from 'vitest'
import { route } from './route'

test('the address says which tab and which series', () => {
  expect(route('')).toEqual({ tab: 'series', id: null })
  expect(route('#series')).toEqual({ tab: 'series', id: null })
  expect(route('#serie-12')).toEqual({ tab: 'series', id: 12 })
  expect(route('#activite')).toEqual({ tab: 'activite', id: null })
  expect(route('#reglages')).toEqual({ tab: 'reglages', id: null })
  expect(route('#nawak')).toEqual({ tab: 'series', id: null })
})
