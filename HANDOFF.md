# Handoff — video-digest (2026-11-25, v3.0)

Read this first when picking the project up in a new Claude Code session.

## Done
- **One skill:** `skills/video-digest/` (ig-digest and media-digest by justyk99, merged; credits in README).
- **Links in (3.0):** `video_digest.py run --urls <file or links>` reads Instagram, YouTube, TikTok or any yt-dlp link. Instagram keeps the Firefox login, pacing and stop rules; other sites are read logged out. Creator handles still work (`list` + `transcribe --all`).
- **Only new knowledge:** SKILL.md judges each item "new or noise" against the Brain; new items get *try now / by hand / later / just good to know*. `by hand` = the PC can run it but the sandbox can't; it never goes in `try_now`. English notes, original term in brackets. Trading = claims, never advice.
- **Choices:** n8n saves every Approve / Reject as `video-digest/choices/<id>.json` in the Brain repo; `brain.py index` tallies them and rejected topics rank lower.
- **goals.md** (`~/video-digest/goals.md`): purpose + areas `ai`, `3d-printing`, `business`, `trading-investing`.
- **Settings in `.env`** at the repo root (template `.env.example`, kept out of git). `ASR_ENGINE=sensevoice|qwen3`; `MAX_FRAMES_LONG` for videos over 10 minutes.
- **Removed in 3.0:** the Sunday task, the session-start check, `creators.txt`, CONTRIBUTING.md, use/park/skip verdicts, `tools.csv`.
- **Installed on the owner's PC (2026-11-25):** ffmpeg (winget, on the user PATH: open a new terminal), yt-dlp, gallery-dl, rapidocr, sherpa-onnx, SenseVoice models.
- Tests: `python -m unittest discover -s skills/video-digest/tests` (no network).

## How it fits together
link or creator → transcript + on-screen text + key frames → card → new or noise against the Brain (+ past choices) → proposal → n8n → Telegram Approve / Reject → note committed to the Brain repo, choice saved in `video-digest/choices/`.

## First real run (2026-11-25)
Two public Instagram reels → transcripts, on-screen text, frames → cards → two `create` proposals (`Topics/ai/claude-code-skills.md`, `Topics/ai/claude-features.md`) → both arrived in Telegram. Found and fixed on the way: rapidocr needs `onnxruntime`. The approval workflow with the choices log runs on the owner's n8n server (Telegram chat id set).

## Confirmed since (2026-11-29)
- Approve / Reject taps in Telegram work; Approve Within Chat is on. `Topics/test.md` and `Topics/README.md` are deleted from the Brain.

## Phone inbox, Approve fix, one interest list (2026-12-31)
- Built from the owner's analyser project, which now also maintains this repo. n8n "video-digest – Link Inbox" (POST `video-digest/links`, same `X-IGD-Secret`) keeps shared links in the data table `video_digest_links`; `scripts/inbox.py check` reads them every 5 minutes. State and log in `~/video-digest/inbox/`.
- The owner's `Interests.md` (Brain repo) is the one interest list. The Conversations workflows write to it after an Approve.
- The owner's `Computer.md` (Brain repo, top folder) holds the PC's specs and the sandbox's limits. `brain.py index` hands it over as `computer`; the sandbox pre-check gets only the part under its sandbox heading. Only the owner edits it. goals.md is not a place for it: the automatic runs never opened that file (checked 2027-01-02).
- Notes in `Topics/` can hold a conversation part between `%% conversations-start %%` and `%% conversations-end %%`. Only the Conversations workflows write there.

## Sandbox testing: built, not yet set up live (2026-11-29)
- Code: `scripts/sandbox.py` (check, run, and the step / screenshot / wait-login / finish commands Claude uses), `sandbox_queue.py`, `sandbox_vm.py`, `sandbox_proxy.py`; in-VM agent and setup in `skills/video-digest/sandbox/agent/`; prompts in `skills/video-digest/sandbox/prompts/`. Offline tests in `tests/test_sandbox.py`.
- n8n: "video-digest – Approve Brain Note" (now offers Test in sandbox) and "video-digest – Sandbox Tests" exist **inactive** on the owner's n8n at automate.jjet.me (personal project). Their webhook nodes got the wrong credential auto-assigned ("MY Holiday Webhook Secret"): switch to the IGD secret before activating. The live approval workflow the owner uses today must be switched off when the new one is activated (same webhook path).
- Design: `docs/superpowers/specs/2026-11-29-sandbox-testing-design.md`; plan: `docs/superpowers/plans/2026-11-29-sandbox-testing.md` (Task 9, the live setup, is open).

## Next
1. **Sandbox live setup (plan Task 9), almost done (2026-11-30):** VM, firewall, `.env` keys, both n8n workflows (active, IGD secret on both webhooks, old approval workflow off) and the live Claude permission checks are done. Task Scheduler is set (2026-11-30): "video-digest sandbox check (logon)" and "… (every 30 min)", both `pythonw sandbox.py check`, log in `~/video-digest/sandbox/sandbox.log`; a manual start returned 0. **First real test done (2026-11-30):** ripgrep, note `Topics/ai/coding-tools.md`. Verdict works, about 4 minutes, VM reverted, queue item in `done/`, "Tested" proposal sent. It showed two bugs, fixed: the Telegram result was refused (too long, Markdown characters), and the odd list was GNOME start-up noise (the "before" record now waits for the desktop to settle). Not yet seen live: the settle wait and the noise filter on a second run.
   - **Fixed the same day:** the "Approve Brain Note" messages had the same Markdown risk. The live workflow (and `n8n/approve-brain-note.workflow.ts`) now escapes `_ * [` and backtick in title, path, summary, sources, tool and claim; its three plain notices dropped `parse_mode: HTML`. Checked live with a test proposal full of those characters: Telegram accepted it (n8n execution 72, left untapped on purpose).
2. YouTube test (`run --urls` with a YouTube link). Transcript titles for links show `(@instagram)` instead of the creator: cosmetic fix.
3. Live creator-handle test (`@creator`, `--max 2`).
4. Link the skill into Claude Code (`mklink /J`, SETUP step 3) so `/video-digest` works in any session.
5. About a week after the n8n upgrade works fine: delete the old n8n backups on the server.

## Later
- **Remote mode** (analyse with the PC off: Oracle server + Pi download relay + private `video-digest-data` repo): design in `docs/superpowers/specs/2026-11-29-remote-mode-design.md`, on hold. Open: accept more than video links (lists, post text); clarify with the owner first.
- **Catch-all router VM for the sandbox:** if many tools come back "needs direct internet" (they ignore the proxy setting), add a tiny router VM between the sandbox and the internet so every connection goes through the filter, not only the ones that read the proxy setting.
- **A second, testing-only Claude account for the sandbox** (instead of or beside `VM_ANTHROPIC_KEY`): flat-price testing of heavy Claude skills (the Roast Room demo cost about $9 per run on the API) and testable claude.ai skills. Needs an option `VM_CLAUDE_LOGIN=pause|snapshot`: `pause` asks the owner to sign in in the VM window on every Claude-tool test (the VM is wiped after each); `snapshot` signs in once inside `clean-base`, so every later tool under test can read that throwaway login. Check Anthropic's terms on a second personal subscription first. Owner's call (2026-11-30): API key for now.

## Rules
- Spare Instagram account only; never the main one.
- Never commit, paste or print `.env` (it holds the webhook secret).
- Only n8n writes to the Brain, after Approve. The skill never writes, commits or pushes in the vault.
- Commit straight to `main` and push, with proper messages (owner's call, 2026-11-25).
- Shell commands for the user: Windows cmd, not PowerShell.
- **Never touch the owner's other VMs**, above all `jetomate-prod` (production). Three layers (2026-11-30): the owner encrypts it in VMware (password only they know); `sandbox_vm.Vm` refuses any VM but `sandbox.vmx` and any path naming it; `~/.claude/settings.json` denies Bash/PowerShell commands and Read/Edit that mention it.
- The sandbox VM is set up (2026-11-30): host-only on VMnet1 (PC 192.168.171.1), firewall rules "video-digest sandbox: …" allow only TCP 3128 from it, agent + portal screenshots verified, `clean-base` retaken. It runs Ubuntu 26.04 (GNOME 50, Wayland only).
