import type { Live, Status } from './types'

/** `trouble` says why what is shown may be old. */
export type View = { status: Status | null; trouble: '' | 'offline' | 'suwayomi' | 'starting' }

export const live = (status: Status | null): Live | null => (status?.ready && status.suwayomi ? status : null)

/** `reply` is null when the read failed. The last full data stays, with whatever is being typed in it. */
export function next(previous: View, reply: Status | null): View {
  if (reply === null) return { status: previous.status, trouble: 'offline' }
  if (live(reply) || !live(previous.status)) return { status: reply, trouble: '' }
  return { status: previous.status, trouble: reply.ready ? 'suwayomi' : 'starting' }
}
