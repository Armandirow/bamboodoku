# Slow download of N chapters: design

## Intent
Download a chosen number of chapters for one manga, optionally paced so the source is less likely to rate limit.

## Approaches
- **A. Fixed pause between chapters (chosen).** Simple and predictable; total time grows with the count.
- **B. Spread over a chosen duration.** Controls the finish time, but needs the app alive for all of it and ignores chapter length.

## Behaviour
- The manga page's Download menu gets **Custom…**: a chapter count and a **Slow download** switch.
- It takes the next N unread chapters that aren't downloaded or queued, skipping locked ones (same rule as "Next 5 Unread").
- Slow chapters fetch one page at a time, with a 30-second pause after each chapter before the next one from that source.
- The download queue shows the countdown to the next chapter.
- Pause and cancel work during the countdown. Resuming does not skip the rest of the pause.
- The slow flag is saved with the queue, so it survives a relaunch. Queues saved by older versions still load.

## Calls made here (change any)
- The queue stays first in, first out: a normal download added behind slow ones from the same source waits its turn.
- Other sources are not slowed.
- The 30-second pause is fixed, with no setting.
- Automatic downloads stay at normal speed.

## Not included
- Guaranteed background completion. iOS may suspend the app; the download continues when it is opened again.
- Keeping a paused queue paused after relaunch (existing behaviour, separate fix).
