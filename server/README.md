# Suwayomi feeder

Downloads the backlog of every library series on the homelab's Suwayomi, slowly.
Planned downloads belong to the `downloader` account (password in
`~/stacks/suwayomi/downloader.env`). Status page: http://192.168.1.201:4568,
main account login.
Runs as the `feeder` service of `~/stacks/suwayomi/compose.yaml` on `bamboo-docker`.

- Tests: `python3 -B -m unittest`
- Deploy: `scp feeder.py page.py bamboo-docker:stacks/suwayomi/feeder/ && ssh bamboo-docker 'cd stacks/suwayomi && docker compose restart feeder'`
- Watch: `ssh bamboo-docker 'cd stacks/suwayomi && docker compose logs -f feeder'`
- Pause: `docker compose stop feeder` (on the VM)
- More accounts: put `FEEDER_ACCOUNTS=name:password,name2:password2` in `~/stacks/suwayomi/feeder.env`
  (`chmod 600`, no commas in passwords), then `docker compose up -d`.

Pacing and the disk floor can be changed on the status page (saved in `feeder-state/settings.json`);
their defaults are the constants at the top of `feeder.py`.

New account (created on the server and watched by the feeder):
`ssh -t bamboo-docker python3 stacks/suwayomi/add_account.py`

Files that exist are given to every follower without using a turn.
