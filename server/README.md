# Suwayomi feeder

Downloads the backlog of every library series on the homelab's Suwayomi, slowly.
Planned downloads belong to the `downloader` account. Status page:
http://192.168.1.201:4568, main account login.

`compose.yaml` runs three services in `~/stacks/suwayomi/` on `bamboo-docker`:
`suwayomi`, `feeder` (this folder, JSON only, not published) and `web`
(`apps/web`, which serves the page and passes `/api/` to the feeder).

## Secrets

Kept on the VM in `~/stacks/suwayomi/`, never in Git (`chmod 600`):

- `.env`: `AUTH_USERNAME` and `AUTH_PASSWORD` (main account), see `.env.example`
- `downloader.env`: `DOWNLOADER_PASSWORD`
- `feeder.env`, optional: `FEEDER_ACCOUNTS=name:password,name2:password2`
  (no commas in passwords), then `docker compose up -d`

## Test

`cd server && python3 -B -m unittest`, and `cd apps/web && npm ci && npm run check && npm test`.

## Deploy

From the repository root, with the changes committed:

```sh
scp server/compose.yaml bamboo-docker:stacks/suwayomi/
scp server/feeder/*.py bamboo-docker:stacks/suwayomi/feeder/
scp server/add_account.py bamboo-docker:stacks/suwayomi/
git archive HEAD apps/web | ssh bamboo-docker 'mkdir -p stacks/suwayomi/web && tar -x -C stacks/suwayomi/web --strip-components=2'
ssh bamboo-docker 'cd stacks/suwayomi && docker compose up -d --build'
```

The feeder reads its code at start: after changing only `server/feeder/`, also run
`ssh bamboo-docker 'cd stacks/suwayomi && docker compose restart feeder'`.

## Run

- Watch: `ssh bamboo-docker 'cd stacks/suwayomi && docker compose logs -f feeder web'`
- Pause: `docker compose stop feeder` (on the VM)
- New account (created on the server and watched by the feeder):
  `ssh -t bamboo-docker python3 stacks/suwayomi/add_account.py`

Sources download next to each other, each at its own pace, daily cap and pause
after a failure. Pacing (shared, or one source's own) and the disk floor can be
changed on the status page (saved in
`feeder-state/settings.json`); their defaults are the constants at the top of
`feeder/feeder.py`.

Files that exist are given to every follower without using a turn.

On the status page, each series can be turned off, limited to a range of chapter
numbers, or told to leave new chapters alone (`feeder-state/series.json`).
Downloaded chapters outside the range can be deleted, for every account; an
account the feeder does not watch keeps its file. The feeder turns Suwayomi's
own auto-download of new chapters off, so new chapters wait while it is stopped.
