# video-digest remote mode: analyse with the PC off (design, 2026-11-29)

> **Status: on hold.** The user wants the sandbox testing built first. Open change before building this: input should
> not be only video links; the user also wants to send other content (e.g. a list of tools or a post's text) and have it
> handled. To be clarified with the user, then folded into section 4.

## Why
The user wants to send a video link from anywhere (e.g. one a friend shared) and get the Brain proposal in Telegram
without the home PC being on. Only sandbox testing of a tool may wait until the PC is on: the Telegram message offers
"Test later", and the test runs when the PC is next on. Tokens spent by Claude on the server are acceptable.
The user also wants transcripts and cards kept in a private GitHub repo rather than only on local disk.

## Goals
- A link sent to the existing Telegram bot is downloaded, transcribed, carded, judged and proposed by the Oracle
  server; the PC can be off.
- Instagram and YouTube see a home internet address, not the data centre, so the spare account is not put at more
  risk than today.
- Transcripts, cards and digests live in a new private repo `video-digest-data`, written by the server and the PC.
- "Test later" queues a tool; when the PC is on, the queue is picked up (the sandbox test itself is a separate design).
- PC mode keeps working as today (`/video-digest` in Claude Code on the PC).

## Non-goals
- The sandbox test itself (next design). This design only builds the queue and the PC-side pickup that announces it.
- Chrome login, scheduled runs, reading whole creators from the server (links only from Telegram; creator listing stays
  a PC feature).
- Any write to the Brain repo by the server other than through the existing n8n approval workflow.

## Anti-goals
- The download relay reachable from the internet (it must answer only inside the Tailscale network).
- Instagram requests from the Oracle data-centre address.
- Other creators' content in any public repo (`video-digest-data` must be private).
- The bot stops doing what its current listener does without the user knowing (the user accepted it may be reworked).

## Machines and their jobs
| Machine | Always on | Job |
|---|---|---|
| Oracle Cloud free tier, Ampere ARM (up to 4 cores, 24 GB) | yes | n8n (already), the pipeline, Claude Code headless, git pushes |
| Raspberry Pi 5, 4 GB, at home | yes | download relay only: Tailscale + a small SOCKS5 proxy (`microsocks`) on its Tailscale address |
| Home PC (Windows) | sometimes | PC mode as today; at login, picks up the test queue |

## Approaches considered
- **Reaching Instagram from the server.**
  - A: straight from Oracle with an exported login. Free, but data-centre addresses get login walls and raise the
    spare account's risk.
  - **B (picked): relay downloads through the Pi at home** over Tailscale; only yt-dlp and gallery-dl use it
    (`--proxy`), so n8n's own traffic is untouched. Needs the Pi on; costs nothing.
  - C: a paid scraping service (e.g. Apify). Works anywhere, costs per reel, links pass through a third party.
- **Where the work runs.**
  - **Oracle (picked):** 4 cores and 24 GB fit the speech model, OCR and Claude Code easily.
  - Pi does everything: no relay needed, but slower and 4 GB is tight with Claude Code.
- **Telegram bot.**
  - **Existing bot (picked, user's choice):** the workflow that already receives the bot's messages gets a branch for
    links. A bot delivers incoming messages to one receiver only.
  - New bot: cleaner, rejected by the user.

## Design

### 1. Private data repo `video-digest-data`
- New private GitHub repo. Layout mirrors the output folder: `<folder>/transcripts/`, `<folder>/cards/`,
  `digests/`, `goals.md`, `test-queue/`, `test-results/`.
- Never in it: `.env`, cookies, `.tmp/`, media, frames (frames are deleted once a card exists, as today),
  `archive.sqlite3`, `brain-index.json`, `proposals/`.
- The output folder on each machine (`~/video-digest`) becomes a clone of this repo; `.gitignore` there keeps the
  never-list out. After a run, the machine commits and pushes; before a run, it pulls.
- "Already read" across machines: `run` skips a link whose `<folder>/transcripts/<id>.md` exists after the pull (the
  local SQLite archive stays per machine for pacing and failures only).
- Access: the server and the PC each push with a fine-grained GitHub token limited to this repo (server) or the
  user's normal git login (PC).

### 2. The server pipeline
- Same code as the repo, set up on Linux ARM: Python venv, ffmpeg, yt-dlp, gallery-dl, sherpa-onnx + SenseVoice
  models, RapidOCR + onnxruntime.
- Code changes (small, tested offline like the rest):
  - `COOKIES_FILE` in `.env`: a Netscape `cookies.txt` of the spare Instagram account; when set, yt-dlp and
    gallery-dl use `--cookies <file>` instead of the Firefox copy. The Firefox path stays for the PC.
  - `DOWNLOAD_PROXY` in `.env` (e.g. `socks5://<pi-tailscale-ip>:1080`): passed as `--proxy` to yt-dlp and gallery-dl
    only. If set and the relay does not answer, the run stops before any request with "download relay is off".
  - Paths and process flags that are Windows-only (`CREATE_NO_WINDOW`, priority class, Firefox profile) already fall
    back on Linux; confirm with the test suite on the server.
- Instagram login on the server: the user exports `cookies.txt` from Firefox on the PC once (a cookie-export add-on)
  and copies it to the server. When Instagram shows a login wall (exit 3), Telegram says "re-export the Instagram
  login from the PC"; the server makes no Instagram request until a newer file is in place.
- Brain access: the server keeps a read-only clone of the Brain repo for `brain.py index` (fine-grained token, read
  only). Proposals go to the n8n webhook on the same server.

### 3. Claude on the server
- Claude Code CLI installed on the server and logged in to the user's **Claude subscription** (user's choice), so server
  runs share the usage limit with the user's own Claude Code sessions. To protect that limit:
  - on the server the whole procedure runs on **Sonnet**, judging included (Opus stays for PC runs);
  - at most **5 server runs a day** (author's call); a sixth link gets "daily limit reached, resend tomorrow";
  - if Claude's usage limit is hit mid-run, the transcripts are still committed and Telegram says
    "Claude limit reached, resend later".
- The skill is linked into the server's `~/.claude/skills/video-digest`.
- A wrapper script `remote_digest.sh "<links>" <chat-id>`:
  1. pulls `video-digest-data` and the Brain clone,
  2. runs `video_digest.py run --urls "<links>"`,
  3. runs `claude -p` with the skill's procedure for steps 2–6 (cards, drop-frames, new or noise, proposals, digest),
     limited to the skill's allowed tools,
  4. commits and pushes `video-digest-data`,
  5. on any failure, sends one Telegram line with the reason (login wall, relay off, download failed, Claude error).
- Only one run at a time (the existing lock); a second link while one runs waits.

### 4. Telegram in and out (existing bot)
- Find the workflow that currently receives the bot's messages (`getWebhookInfo` shows its URL, which names the
  workflow's webhook) and add a branch: a message containing one or more `http(s)://` links from the user's own chat id
  → reply "Reading N link(s)…" → n8n SSH node runs `remote_digest.sh` on the server host in the background.
  Messages from anyone else are ignored. What the workflow does today is listed and reported to the user before it
  changes.
- The approval workflow stays as it is (Approve Within Chat already works). New: after a note with any item marked
  `try now` is approved, a second message "Test <tool> in the sandbox later?" with **Test later** / **No**.
- **Test later** writes `test-queue/<id>.json` (tool, link, source reel, the card's install hints, date) to
  `video-digest-data` through the GitHub node.

### 5. PC pickup of the test queue
- A Task Scheduler task at user logon runs `python video_digest.py test-queue` (new command): pulls
  `video-digest-data`; if `test-queue/` holds items, sends one Telegram line "N tool test(s) waiting" and leaves them for
  the sandbox step (next design). Nothing is installed anywhere by this design.

### 6. Pi relay
- Install Tailscale on the Pi (Raspberry Pi OS 64-bit), join the same tailnet as the server.
- Install `microsocks`, bound to the Pi's Tailscale address only, port 1080, started by systemd at boot.
- Tailscale ACL: only the Oracle server may reach the Pi on port 1080.
- Check: from the server, `curl --proxy socks5://<pi>:1080 https://ifconfig.me` shows the home address.

## Decided by the user
- Oracle server (Ampere ARM) does the work; PC off except for sandbox tests.
- Downloads go through a Raspberry Pi 5 (4 GB) at home; the spare laptop is not used for now.
- Existing Telegram bot; its current listener may be reworked.
- Transcripts go to a new private GitHub repo.
- Claude token use on the server is acceptable.

## Calls made after the builder check (author's calls, correct them if wrong)
- **A link that cannot be read is reported, not kept.** The Telegram line quotes the link and says what to fix
  (relay off, re-export the login, rate limit: wait a day) and to resend it afterwards. No pending-links store.
- **Busy server:** the wrapper takes its own lock and waits for a running digest instead of refusing.
- **No Instagram from the data centre, Claude included:** on the server, Claude's WebFetch and WebSearch may not open
  `instagram.com`; only yt-dlp and gallery-dl through the Pi relay reach it.
- **Claude runs as its own Linux user** with no access to n8n's files or credentials.
- **Relay allow-list on the Pi itself** (firewall: only the Oracle server's Tailscale address on port 1080), on top of
  the Tailscale ACL, which is edited without removing other devices' access.
- **Proposals carry a structured `try_now` list** (tool names) so n8n can ask "Test <tool> later?".
- **Pushes from the server, the PC and n8n to `video-digest-data`:** pull with rebase, then retry once.
- **Every run ends with one Telegram line**, also when everything was noise ("2 links read, nothing new").
- **SKILL.md rules updated** for remote mode ("your own computer only", "never commit the output folder" now say: the
  server is allowed; the output goes only to the private data repo).
- **Long YouTube videos** download at a capped resolution (720p) to spare the home connection.

## Left to the builder
Exact names of commands, flags and files; how `remote_digest.sh` passes the procedure to `claude -p`; the n8n SSH
node versus another way to start the script on the host; the `cookies.txt` export add-on to recommend; test structure.
