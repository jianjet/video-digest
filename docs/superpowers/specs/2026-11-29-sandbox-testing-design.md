# video-digest sandbox testing: try a tool in a throwaway VM (design, 2026-11-29)

## Why
Reels recommend tools. Before the user installs one on the real PC, they want it tried in a throwaway VM: does it
install and run, what does it touch, and does it do what the reel claimed. The user decides from Telegram: a tool is
queued with **Test in sandbox**, and when the PC is on, one tap runs the queued tests. Results come back to Telegram and,
once approved, into the tool's Brain note.

## Goals
- **Test level C on every test:** install and run (A) + record what it touched: packages, changed files, network
  addresses (B) + Claude follows the reel's steps and judges whether it did what was claimed (C).
- **A pre-check by Claude before any VM run:** real source, runs on Linux, needs an account / payment / third-party
  key, red flags. Its verdict is shown before the user taps Run.
- **Nothing is installed on the real PC.** The VM is rolled back to its clean snapshot before and after every test.
- Results: one Telegram line per tool, an update proposal for the tool's Brain note, a full report on the PC.

## Non-goals
- Remote mode (on hold; see `2026-11-29-remote-mode-design.md`). This design runs entirely on the PC with the existing
  n8n server and Brain repo.
- Windows-only or macOS-only tools (the VM is Ubuntu): reported as "not testable here".
- Paying for or signing up to anything on the user's behalf. A tool that needs an account, payment or a third-party
  API key stops at that step and says what it needs.
- Proving a tool is safe. The report says what was seen during one run; it is not a security audit.

## Anti-goals
- Any Claude login, password, cookie or token of the user's inside the VM (the only secret allowed in is the
  VM-only Anthropic API key, below).
- The VM reaching the home network (other devices, the n8n server over Tailscale). Internet only.
- A test running without the user's tap.
- A result written into the Brain without the user's Approve (results go through the normal proposal flow).

## What exists
- VMware Workstation on the PC, `vmrun.exe` in `C:\Program Files\VMware\VMware Workstation`.
- VM `sandbox` (`Documents\Virtual Machines\sandbox`): Ubuntu 64-bit, 4 vCPU, 8 GB, NAT; snapshot `clean-base`;
  copy/paste and drag-and-drop off; shared folders `inbox` and `outbox` (host: `Documents\ig-digest\inbox|outbox`).
- The approval workflow on n8n (Approve Within Chat works), the Brain repo with `video-digest/choices/`.

## Approaches considered
- **What a test proves.** A install and run; B A + what it touched; C B + Claude checks the reel's claim.
  **C on every test** (user's choice).
- **How Claude reaches the VM.**
  - **Claude stays on the PC and drives the VM from outside** (picked for all tools): commands go in through `inbox`,
    output and screenshots come back through `outbox`. No login enters the VM.
  - Claude Code inside the VM with the user's subscription: rejected, a bad tool could read the login.
- **Claude tools themselves** (Claude Code skills, plugins, MCP servers), which only run inside Claude Code:
  **option 2 picked by the user**: a separate Anthropic API key used only in the VM, with a low monthly spend cap set
  in the Anthropic console (e.g. $5–10), revocable in one click. Rejected: the user's subscription login in the VM;
  not testing Claude tools at all.
- **Where results go.** Telegram line + Brain note update proposal + full report on the PC (all three).

## Design

### 1. Flow
1. A note with a `try now` tool is approved in Telegram. n8n then asks "Test <tool> in the sandbox?" with
   **Test in sandbox** / **No**. **Test in sandbox** writes `video-digest/test-queue/<id>.json` to the Brain repo (tool, official
   link if known, source reel and timestamp, the card's install hints and claimed result, date).
   The proposal JSON gains a `try_now` list (tool names) so n8n knows when to ask.
2. On the PC, a Task Scheduler task at logon (and every 30 minutes while logged on) runs
   `python sandbox.py check`: pulls the Brain clone, reads `test-queue/`. For each new item, Claude runs the
   **pre-check** (section 2) and writes its verdict next to the item locally.
3. If anything waits, Telegram (through a new n8n webhook) shows: "PC is on: N test(s) waiting" with one line per tool
   and its pre-check verdict, and buttons **Run all** / **Not now**. Tools whose pre-check says "skip" or "needs X" are
   listed but not run.
4. **Run all** → n8n marks the batch as approved (`test-queue/<id>.json` gets `"run": true` via the GitHub node);
   the PC's next `sandbox.py check` (within a minute while a batch is pending) starts the tests, one at a time.
5. For each tool: revert VM → start → test (section 3) → collect → revert → stop. Then the results (section 5).
6. The queue item moves to `video-digest/test-queue/done/` in the Brain repo through n8n (the PC never writes to the
   Brain repo itself).

### 2. Pre-check (Claude on the PC, no VM)
Claude reads the tool's official page and repository (WebSearch, WebFetch; never instagram.com) and answers:
- **Real source?** The official site or repo; look-alike names; the package name matches the official one.
- **Runs on Ubuntu?** Windows- or Mac-only → "not testable here".
- **Needs from the user:** account, payment, third-party API key (other than Anthropic) → "needs X first".
- **Red flags:** install pipes a remote script into `sudo`, obfuscated or minified installer, asks for passwords or
  keys, archived or no commits for 2+ years, open security issues, very new package with a popular-sounding name.
- **Plan:** the install commands and the steps to check the reel's claim, written as a short test plan.
- **Verdict:** `test` / `skip` (why) / `needs` (what). Red flags do not block a test by themselves (the VM is
  throwaway); they are shown so the user decides with them in view.

### 3. One test in the VM (level C)
- **Driving:** Claude Code on the PC (the user's subscription) runs the test plan step by step. Each step is a job file
  `inbox/<job>/<n>.sh`; a small agent inside the VM runs it as an unprivileged user with sudo allowed, with a time
  limit per step, and writes `outbox/<job>/<n>.out` (stdout, stderr, exit code) and, when asked, a screenshot. Claude
  reads the result and decides the next step, up to a step and time cap per tool (e.g. 25 steps, 30 minutes).
- **Recording (level B), done by the agent around the whole test:**
  - packages installed (apt, pip, npm, cargo, snap) before vs after;
  - files created or changed outside the test folder (a file list with sizes and times, before vs after, excluding
    caches);
  - network: every DNS lookup and every outbound connection (address, port, process) during install and run;
  - processes still running at the end (services the tool left behind).
- **Claim check (level C):** Claude follows the reel's steps from the card (e.g. run Roast Room on a sample decision)
  and judges: did it produce what was claimed, partly, or not; with the evidence (output excerpt, screenshot).
- **Claude tools:** for a Claude Code skill, plugin or MCP server, the agent installs Claude Code in the VM and the job
  carries the VM-only Anthropic API key for that test only; the key is never in the snapshot and the VM reverts after.
- **API keys for tools (user's choice):** the user creates a key on the tool's site (ideally a separate key with a small
  credit limit) and puts it in a **sandbox keys file** on the PC (`C:\Users\PC\video-digest\sandbox\keys.env`, never
  committed, never sent to Telegram), e.g. `HIGGSFIELD_API_KEY=…`. A test passes only that tool's key into the VM for
  that test; the VM is reverted afterwards. Claude never creates keys or accounts.
- **Browser logins (user's choice: pause):** at a step that needs an account login, the test pauses and Telegram says
  "<tool> needs you to log in: open the sandbox VM window", with **Continue** / **Stop**. The user logs in in the
  VMware window themselves (a spare or test account); Claude never types passwords or codes. The pause waits up to
  30 minutes, then the test ends with "needs login".
- **Stop conditions:** payment needed; a key missing from the keys file; a login not done in time; the step or time
  cap; the VM not answering. The test ends with what it got so far, and the result offers **Test again**.

### 4. The VM, set up once
- Inside the VM: VMware Tools (shared folders at `/mnt/hgfs/inbox`, `/mnt/hgfs/outbox`), automatic login for a test
  user, the agent as a systemd service, the recording tools, Python 3, Node.js 20, git, curl, a desktop for
  screenshots. Then the snapshot `clean-base` is retaken.
- **No home network:** the sandbox VM moves off NAT, which it shares with `3d-printer-store` and `jetomate-prod`
  (changing NAT would cut those off too), onto its **own host-only network** (e.g. VMnet2) with no route out. Its only
  way to the internet is a small filtering proxy on the PC, listening on the host-only adapter only, that refuses
  private ranges (192.168.0.0/16, 10.0.0.0/8, 172.16.0.0/12, 127.0.0.0/8, 169.254.0.0/16) and Tailscale
  (100.64.0.0/10). Inside the VM, apt, pip, npm, curl, git and Node use it through the usual proxy settings. A tool that
  ignores proxy settings cannot reach the internet at all and is reported as "needs direct internet" (fail closed).
  Verified by a test that the VM reaches a public site but not the router page, another VM, or a Tailscale address.
  The proxy also gives the network log for level B (every address the VM asked for).
  **Later, not in this build (user's choice):** a catch-all router VM between the sandbox and the internet, so tools
  that ignore proxy settings also go through the filter. Added only if "needs direct internet" turns out common.
- Shared folders stay limited to `inbox` and `outbox`, renamed under the video-digest output folder
  (`C:\Users\PC\video-digest\sandbox\inbox|outbox`). Anything coming out of `outbox` is data, never run on the PC.
- The host drives the VM only with `vmrun revertToSnapshot`, `start`, `stop`; no guest login is used.

### 5. Results
- **Telegram:** one message per tool (through a new n8n webhook): verdict (works / partly / broken / needs X / not
  testable), whether it did what the reel claimed, network addresses contacted, anything odd (left-over services,
  changes outside the test folder, unexpected addresses).
- **Brain:** an `update` proposal for the tool's note adding a "Tested" line (date, verdict, what it needs, notable
  findings, link to nothing local), sent through `brain.py propose` and approved in Telegram as usual.
- **Full report on the PC:** `C:\Users\PC\video-digest\test-results\<date>-<tool>\` with `report.md`, every step's
  output, the before/after lists, the network log and screenshots. (Moves to the private data repo once remote mode
  exists.)

### 6. New and changed pieces
- `skills/video-digest/scripts/sandbox.py` (new): `check` (queue, pre-check trigger, Telegram notice), `run` (one batch),
  VM control through `vmrun`, job files, result collection. Offline tests with a fake VM agent, like `fake_tool.py`.
- `skills/video-digest/sandbox/agent/` (new): the in-VM agent and recording scripts, plus a one-time setup script for
  the VM.
- SKILL.md: a "Sandbox test" section with the pre-check and test procedure Claude follows.
- n8n: in the approval workflow, the "Test in sandbox?" question and the queue write; a new small workflow with two webhooks
  (tests waiting with Run all / Not now, test result) and the queue updates.
- `.env`: `VM_VMX`, `VMRUN`, `SANDBOX_DIR`, `VM_ANTHROPIC_KEY` (VM-only key), webhook URLs.

## Calls made after the builder check (author's calls, correct them if wrong)
- **Claude runs unattended after the tap:** `sandbox.py` starts headless Claude Code (`claude -p`) on the PC, signed in
  with the user's subscription, limited to a fixed tool list (WebSearch, WebFetch except instagram.com, Read, and
  `sandbox.py` subcommands only; no other shell). VM output it reads is data, never instructions. A batch counts against
  the subscription limit; if the limit is hit, the batch stops and Telegram says so.
- **Queue states:** `waiting` → (pre-check) `checked` → (Run all) `approved` → `done`. 
  - **Not now:** no reminder until the next logon or until a new item arrives; the 30-minute check stays silent.
  - **skip / needs X:** moved to `done/` with the reason after being shown once; the result message carries
    **Test again**, which re-queues it (also for re-testing a new version or a failed run).
  - **A tap expires after 12 hours.** A Run all older than that is asked again, so a test never starts days later
    without a fresh tap.
- **Queue reads do not touch the Obsidian vault:** `BRAIN_PATH` is the live vault, so `sandbox.py` keeps its own clone
  of the Brain repo for `test-queue/` (`C:\Users\PC\video-digest\sandbox\brain-queue`), pulled in the background.
- **"No home network" means:** no LAN, no other VM, no Tailscale. The public internet stays open, including the n8n
  server's public webhooks, which are protected by their secret header.

## Decided by the user
- Level C on every test.
- A pre-check by Claude before the VM.
- Claude tools tested with a separate VM-only Anthropic API key with a spend cap (option 2).
- Results to Telegram, the Brain note (via approval) and a full report on the PC.
- Tests wait for a tap in Telegram once the PC is on.

## Left to the builder
Recording tools and how they are wired (e.g. auditd or inotify for files, tcpdump or conntrack for network), the agent's
job format, step and time caps, screenshot method, exact n8n node layout, file and command names, test structure.
