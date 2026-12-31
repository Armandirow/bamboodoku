import type { Status } from './types'

export type View = { status: Status | null; offline: boolean }

/** `reply` is null when the read failed: keep what was shown. */
export function next(previous: View, reply: Status | null): View {
  if (reply === null) return { status: previous.status, offline: true }
  return { status: reply, offline: false }
}
