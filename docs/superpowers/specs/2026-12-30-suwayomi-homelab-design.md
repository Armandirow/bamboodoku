# Suwayomi on the homelab: design

## Intent
Fetch new and unread chapters on the home server, even with the app closed, so they download fast from home at any time.

## Goals
- The server checks for new chapters on its own and downloads them.
- The phone can copy them from the server and read offline.

## Not included
- Access from outside the home network.
- Changes to Bamboodoku's code.
- A patched Suwayomi.
- Cloudflare bypass (FlareSolverr), unless a source needs it.

## Approaches
- **A. Own service running the Aidoku sources.** Same library as the app, controlled pacing; needs the source runner adapted to Linux.
- **B. Suwayomi-Server (chosen).** Ready made, runs in Docker; separate sources and library, no download delay setting.

The user chose B, and may also move to one of Suwayomi's clients.

## Setup
- VM `bamboo-docker`, folder `~/stacks/suwayomi/`, image `ghcr.io/suwayomi/suwayomi-server` pinned to the stable release (v2.4.2373 at time of writing; check the tag when deploying).
- LAN only: `192.168.1.201:4567`. Data and downloads under `./data`.
- Login turned on; the password is generated on the VM.
- Auto-download of new chapters on; library update every 12 hours (the default).
- Series with unread or unstarted chapters are included in updates and auto-download (the defaults skip them). Set in `data/server.conf`; completed series are still skipped.
- Chapters saved as CBZ.
- The user chooses the extension store and sources.
- Unread chapters already out are queued once by hand when a manga is added.

## Pacing
Suwayomi's download loop has no pause between chapters. It downloads one chapter at a time per source. We start with that, and revisit only if a source blocks or rate limits the server. Delays inside a chapter or inside an extension were not checked.

## Client
Start with Bamboodoku's built-in Suwayomi source, which needs no code and keeps the current reader. Tsumiru, Suwayomi's iOS client, lists offline reading and can be tried on the same server (sideloaded). The bundled web client showed no offline reading on the phone in its documentation.

## Done when
- A chapter downloaded by the server can be downloaded to the phone and read offline.
- A newly released chapter appears downloaded without any client open.

## Changes after first deploy (same day)
- Preview build v2.4.2539, pinned by digest, with `ui_login` for multiple accounts. Auto-download settings are now per account. Backup of the earlier install: `~/backups/suwayomi/` on the VM.
- A small script, `tools/suwayomi-feeder/`, downloads each library series from chapter 1: one every 3 minutes, 300 a day at most, pausing after failures (10 min, 30 min, 1 h, then doubling up to 24 h; success resets it).

## Download service and superadmin page (approved)
- Planned downloads belong to a dedicated `downloader` account, not to a person. Deleting in a personal account no longer frees disk space.
- Readers' libraries still need their logins: Suwayomi keeps them private.
- Downloads started by a user go next, without pacing, and show as forced (new releases Suwayomi queues itself show the same way).
- View-only page on `192.168.1.201:4568`, main account login: current download with progress, forced, next planned, per-series progress and estimate, pacing status.
- Built into the feeder rather than a second service, so there is one source of truth.
