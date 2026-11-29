# Sandbox Testing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A "Test in sandbox" tap in Telegram queues a tool; with the PC on, Claude pre-checks it, the user taps Run all, and Claude drives a throwaway Ubuntu VM (install, record, check the reel's claim), reporting to Telegram, the Brain (via approval) and a local report.

**Architecture:** Python on the PC (`sandbox*.py` beside the existing scripts) controls the VM with `vmrun`, talks to a small agent inside the VM through the `inbox`/`outbox` shared folders, and runs a filtering proxy that is the VM's only way out. Headless Claude Code (`claude -p`) does the pre-check and drives each test through `sandbox.py` subcommands. n8n handles Telegram buttons and writes queue state to the Brain repo.

**Tech Stack:** Python 3.12+ stdlib (asyncio, ipaddress, subprocess, unittest), VMware Workstation `vmrun`, Ubuntu guest with systemd, Claude Code CLI, n8n.

**Spec:** `docs/superpowers/specs/2026-11-29-sandbox-testing-design.md`

## Global Constraints
- Nothing is installed on the real PC; the VM is reverted to `clean-base` before and after every test.
- No user login, password, cookie or token in the VM; only the VM-only `VM_ANTHROPIC_KEY` (Claude tools) and the one tool key from `keys.env` for that test.
- VM network: host-only only (VMnet1); its sole way out is the filtering proxy, which refuses 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 127.0.0.0/8, 169.254.0.0/16, 100.64.0.0/10, ::1, fc00::/7, fe80::/10. NAT and the other VMs (`3d-printer-store`, `jetomate-prod`) are not touched.
- No test runs without a Run all tap less than 12 hours old.
- The PC never writes the Brain repo or the vault; queue changes go through n8n. `BRAIN_PATH` (the vault) is never pulled by the sandbox.
- Claude never types passwords or codes, never creates accounts or keys, never opens instagram.com.
- Secrets live in `.env` and `~/video-digest/sandbox/keys.env`; neither is committed, logged or sent to Telegram.
- Offline tests: `python -m unittest discover -s skills/video-digest/tests` ends `OK`. Commit to `main` and push after each task.

## Review Focus
1. A Run all tap older than 12 hours: `check` must ask again, not run (test in Task 2).
2. The proxy given a public name that resolves to a private address (DNS rebinding, e.g. `localtest.me` → 127.0.0.1): refused (test in Task 3).
3. The agent not answering after VM start (VMware Tools slow, shared folders not mounted): the run ends that tool with "VM not answering", reverts, goes on (test in Task 4).
4. A step whose output is huge or binary: stdout/stderr capped at 20 000 characters each, decoded with replacement (test in Task 5).
5. The keys file missing a key the pre-check asked for: the test stops with "needs <KEY> in keys.env", no VM start (test in Task 6).

---

### Task 1: `try_now` in proposals
**Files:** Modify `skills/video-digest/scripts/brain.py` (`check`); Test `skills/video-digest/tests/test_video_digest.py` (`Brain`).
**Produces:** the proposal payload carries `"try_now": [{"tool": str, "link": str, "claim": str, "install_hints": str}]` (default `[]`), validated: a list of objects with a non-empty `tool` ≤ 120 chars.
- [ ] Test `test_try_now_is_passed_through`: proposal with one try_now entry → sent body has it unchanged; `test_bad_try_now_is_refused`: `"try_now": "x"` → `cmd_propose` returns 1, nothing sent.
- [ ] Implement in `check()`; document the field in SKILL.md's proposal shape.
- [ ] Suite OK; commit `feat: proposals carry a try_now list for sandbox tests`; push.

### Task 2: Queue and `sandbox.py check`
**Files:** Create `skills/video-digest/scripts/sandbox_queue.py`, `skills/video-digest/scripts/sandbox.py`; Modify `scripts/vd_config.py` (DEFAULTS); Test `skills/video-digest/tests/test_sandbox.py`.
**Produces:**
- `QueueItem` (dataclass): `id, tool, link, source, claim, install_hints, queued_at, state ('waiting'|'approved'), approved_at: str|None`.
- `load_queue(clone: Path) -> list[QueueItem]` reads `video-digest/test-queue/*.json` (not `done/`); bad files skipped with a warning list.
- `sync_clone(clone: Path, repo_url: str) -> str|None` clones once, then `git pull --ff-only`; returns a warning or None. Repo URL from `.env` `BRAIN_REPO_URL`.
- Local state `~/video-digest/sandbox/state/<id>.json`: `{"precheck": {...}|null, "notified_at": str|null}`.
- `run_ready(item, now) -> bool`: `state == 'approved'` and `approved_at` within 12 h.
- `notify(kind: str, payload: dict, cfg) -> int` POSTs `{"kind": kind, **payload}` to `SANDBOX_WEBHOOK_URL` with the `X-IGD-Secret` header (reuse `brain.send`).
- `sandbox.py check [--logon]`: `--logon` (the Task Scheduler logon trigger) clears every `notified_at`, so waiting items are announced once per logon. Sync clone → for items with no precheck, run the pre-check (Task 6's `precheck(item)`; injectable) → if any item is waiting and has no `notified_at` (new item, or first check since logon), `notify("waiting", {"items": [...id, tool, verdict, reason...]})` and set `notified_at` on all listed items → if any item is `run_ready`, start `sandbox.py run` (Task 6) in the background → exit 0. Silent when nothing changed.
- vd_config DEFAULTS: `VMRUN`, `VM_VMX`, `SANDBOX_DIR` (`~/video-digest/sandbox`), `SANDBOX_WEBHOOK_URL`, `BRAIN_REPO_URL`, `VM_ANTHROPIC_KEY`, `SANDBOX_MODEL` (`sonnet`), `SANDBOX_MAX_STEPS` (25), `SANDBOX_MAX_MINUTES` (30), `PROXY_PORT` (3128).
- [ ] Tests (temp git repo as the Brain, fake precheck, fake notifier): new item → precheck called once, one `waiting` notice; second `check` → silent; new item → notice again; `check --logon` → notice again; `approved_at` 13 h old → not run, notice asks again; 2 h old → run started; broken JSON file → skipped, others work.
- [ ] Implement; suite OK; commit `feat: sandbox queue and check`; push.

### Task 3: Filtering proxy
**Files:** Create `skills/video-digest/scripts/sandbox_proxy.py`; Test `tests/test_sandbox.py` (`Proxy`).
**Produces:** `serve(bind: str, port: int, log_path: Path) -> asyncio.Server`; `python sandbox_proxy.py --bind <host-only ip> --port 3128 --log <file>`. Handles HTTP `CONNECT host:port` and plain `GET/POST http://…`. Resolves the name itself (`getaddrinfo`), refuses (403) when **any** resolved address is in a blocked range, else connects to the first allowed address. Logs one JSON line per request: `{"t", "method", "host", "port", "addrs", "allowed": bool, "bytes_up", "bytes_down"}`.
- `is_blocked(addr: str) -> bool` with the Global Constraints ranges.
- [ ] Tests: `is_blocked` true for 10.1.2.3, 172.20.0.1, 192.168.1.1, 127.0.0.1, 169.254.1.1, 100.100.1.1, ::1, fd00::1; false for 1.1.1.1. Live loopback test: a local echo server on 127.0.0.1 behind the proxy → CONNECT refused 403 and logged `allowed: false`; a name resolving to 127.0.0.1 (patched resolver) → refused (rebinding); a patched public resolution to the echo server with `is_blocked` patched → tunnel works, bytes logged.
- [ ] Implement; suite OK; commit `feat: filtering proxy for the sandbox VM`; push.

### Task 4: VM control and the job protocol (host side)
**Files:** Create `skills/video-digest/scripts/sandbox_vm.py`; Test `tests/test_sandbox.py` (`VmJobs`) with `tests/fake_vmrun.py` and a fake agent thread.
**Produces:**
- `Vm(vmrun: str, vmx: Path, inbox: Path, outbox: Path)`: `revert()` (`revertToSnapshot clean-base`), `start()` (`start <vmx> nogui`), `stop()` (`stop <vmx> hard`), `wait_ready(timeout=180) -> bool` (agent's `outbox/agent-alive` touched within 10 s), `network_mode() -> str` (reads `ethernet0.connectionType` from the vmx).
- `run_job(job: str, n: int, request: dict, timeout: int) -> dict`: writes `inbox/<job>/<n>.json` atomically (`.tmp` then rename); waits for `outbox/<job>/<n>.json`; returns it, or `{"error": "timeout"}`.
- Request kinds: `{"kind": "shell", "cmd": str, "timeout": int, "env": {}}`, `{"kind": "screenshot"}` (result has `"png": "<n>.png"`), `{"kind": "record"}` (packages, file list, processes), `{"kind": "put-secret", "name": str, "value": str}` (written to `/run/vd-secrets/<name>`, tmpfs).
- [ ] Tests: fake agent answers → `run_job` returns its result; no answer → `{"error": "timeout"}` within the timeout; `wait_ready` false when `agent-alive` is stale; `network_mode()` reads `hostonly`; `revert/start/stop` call fake vmrun with exactly `-T ws revertToSnapshot <vmx> clean-base`, `-T ws start <vmx> nogui`, `-T ws stop <vmx> hard`.
- [ ] Implement; suite OK; commit `feat: sandbox VM control and job protocol`; push.

### Task 5: The agent inside the VM and its one-time setup
**Files:** Create `skills/video-digest/sandbox/agent/vd_agent.py`, `.../vd-agent.service`, `.../setup_vm.sh`, `.../README.md`; Test `tests/test_sandbox.py` (`Agent`, runs the agent loop against temp folders with `sys.executable -c` commands).
**Produces:**
- `vd_agent.py --inbox /mnt/hgfs/inbox --outbox /mnt/hgfs/outbox`: stdlib only; touches `outbox/agent-alive` every 5 s; runs each new request once, in order per job; `shell` runs as user `tester` via `sudo -u tester bash -lc`, with the request's timeout, env plus `http_proxy`/`https_proxy`/`HTTP_PROXY`/`HTTPS_PROXY`/`no_proxy` pointing at the host proxy; stdout/stderr each capped at 20 000 chars, decoded with `errors="replace"`; `screenshot` via `gnome-screenshot -f` (fallback `import -window root`); `record` returns `{"packages": {"apt": [...], "pip": [...], "npm": [...], "snap": [...]}, "files": [[path, size, mtime]...] under /home /etc /usr/local /opt /var/lib excluding caches, "processes": [...]}`; `put-secret` writes `/run/vd-secrets/<name>` mode 600 owned by tester.
- `setup_vm.sh` (run once by the user in the VM): creates `tester` with passwordless sudo, autologin, apt proxy config, `/etc/environment` proxy lines, installs python3, nodejs 20, git, curl, gnome-screenshot, imagemagick, open-vm-tools; installs and enables the service; prints what to check.
- [ ] Tests: a `shell` request printing 50 000 chars → stdout length 20 000; a non-UTF-8 output → decoded, no crash; a request over its timeout → `{"exit": null, "error": "timeout"}`; the same request file twice → run once; `agent-alive` refreshed.
- [ ] Implement; suite OK; commit `feat: in-VM sandbox agent and setup script`; push.

### Task 6: Pre-check, test run, login pause, results
**Files:** Modify `skills/video-digest/scripts/sandbox.py`; Create `skills/video-digest/sandbox/prompts/precheck.md`, `.../prompts/test.md`; Test `tests/test_sandbox.py` (`Run`, with fake Vm, fake proxy, fake claude command).
**Produces:**
- `precheck(item) -> dict` runs `claude -p` (model `SANDBOX_MODEL`, `--allowedTools "WebSearch,WebFetch"`, prompt `precheck.md` + the item as data) and parses its final JSON: `{"verdict": "test"|"skip"|"needs", "reason": str, "needs": [str], "keys": [str], "claude_tool": bool, "red_flags": [str], "plan": [str]}`. Invalid output → `{"verdict": "needs", "reason": "pre-check failed: <why>"}`.
- `sandbox.py run`: for each `run_ready` item with verdict `test`, one at a time: missing key in `keys.env` → result `needs`, no VM; `network_mode() != "hostonly"` → stop the whole run with "VM not on host-only network"; else revert → start proxy on the VMnet1 host address → start VM → `wait_ready` (false → result "VM not answering") → `record` (before) → put keys (`VM_ANTHROPIC_KEY` only when `claude_tool`) → `claude -p` with `test.md`, allowed tools `Read` and `Bash(python <sandbox.py> step:*)`, `Bash(python <sandbox.py> screenshot:*)`, `Bash(python <sandbox.py> wait-login:*)`, `Bash(python <sandbox.py> finish:*)` only → `record` (after) → stop proxy → revert → stop VM.
- Claude-facing subcommands (all print JSON): `step --cmd "<shell>" [--timeout 300]` (counts against `SANDBOX_MAX_STEPS` and `SANDBOX_MAX_MINUTES`; over the cap → `{"error": "cap"}`), `screenshot`, `wait-login --tool <name>` (notify `login` with Continue/Stop; polls the clone's `test-queue/control/<id>.json` every 15 s up to 30 min; returns `continue`|`stop`|`timeout`), `finish --verdict works|partly|broken|needs|untestable --claim yes|partly|no|unknown --summary "<text>"`.
- Results per tool: `~/video-digest/test-results/<date>-<slug>/report.md` (plan, steps with outputs, before/after diff, proxy log, screenshots), `notify("result", {...verdict, claim, addresses, oddities, test_again: id})`, and an `update` proposal for the tool's Brain note adding a `- Tested <date>: <verdict> …` line, sent with `brain.py propose` (skipped with a warning when no note names the tool).
- Diff of `record` before/after: new packages, new or changed files (outside `/home/tester/work`), processes still running that were not there before.
- [ ] Tests: precheck JSON parsed; bad JSON → `needs`; missing key → `needs`, fake Vm never started; `network_mode` `nat` → run stops before revert; fake claude calling `step`/`finish` → report written, `result` notified, revert called twice (before and after); step cap → `{"error": "cap"}`; `wait-login` → `continue` when the control file appears, `timeout` after the (patched short) limit.
- [ ] Implement; suite OK; commit `feat: sandbox pre-check, test run, login pause and results`; push.

### Task 7: n8n
**Files:** Modify `n8n/approve-brain-note.json`; Create `n8n/sandbox.json`.
- [ ] Approval workflow: after **Notify Saved**, if `try_now` is non-empty, per tool a Telegram approval "Test <tool> in the sandbox?" (**Test in sandbox** / **No**); Test in sandbox → GitHub create `video-digest/test-queue/<id>.json` (`state: "waiting"`, fields of `QueueItem`).
- [ ] Sandbox workflow: webhook `video-digest/sandbox` (Header Auth, same secret), switch on `kind`:
  - `waiting` → Telegram list + **Run all** / **Not now**; Run all → GitHub edit each listed item: `state: "approved"`, `approved_at: now`.
  - `login` → "<tool> needs you to log in: open the sandbox VM window" + **Continue** / **Stop** → GitHub create `test-queue/control/<id>.json` `{"answer": "continue"|"stop"}`.
  - `result` → Telegram summary + **Test again**; then move the item to `test-queue/done/` (create there, delete original); Test again → create it back in `test-queue/` with `state: "waiting"`.
- [ ] Validate both JSON files parse; commit `feat: n8n for sandbox tests`; push.

### Task 8: Procedure and docs
**Files:** Modify `skills/video-digest/SKILL.md` (section "Sandbox test": the step-4 `try_now` field, what the pre-check and test prompts do, keys file, results), `SETUP.md` (section "Sandbox": vmx network to host-only, VM setup, snapshot, keys, VM API key, n8n import, Task Scheduler entries), `HANDOFF.md`, `CHANGELOG.md`, `.gitignore` (`sandbox/`, `test-results/` stay outside the repo anyway; add `keys.env`).
- [ ] Write; suite OK; commit `docs: sandbox testing`; push.

### Task 9: Live setup and first test (with the user)
- [ ] Switch the `sandbox` vmx to host-only (VMnet1) with the VM off; confirm the other two VMs still read `nat`.
- [ ] User runs `setup_vm.sh` in the VM console; check `agent-alive` appears in `outbox`; retake `clean-base`.
- [ ] Start the proxy; from the VM: a public site works, `192.168.x.1`, another VM's address and a `100.x` Tailscale address are refused; no direct route out (`curl --noproxy '*' https://example.com` fails).
- [ ] Review checks (final review I-2, I-3, I-5): a Windows Firewall rule on VMnet1 allows only TCP 3128 from the VM, and a port scan of the PC from the VM finds nothing else open; in a headless test run, Claude reading a file outside the test folder (e.g. `.env`) is denied, and `step --cmd "$(whoami)"` is denied; the installed Claude Code accepts `--strict-mcp-config --mcp-config '{"mcpServers": {}}'`.
- [ ] User creates the VM-only Anthropic key with a spend cap and adds `VM_ANTHROPIC_KEY` to `.env`; imports both n8n files; Task Scheduler: `sandbox.py check` at logon and every 30 minutes.
- [ ] First live test on a harmless CLI tool (e.g. `ripgrep`) end to end: Test in sandbox → waiting notice → Run all → result in Telegram → Brain update proposal → report on disk.
- [ ] HANDOFF updated with the outcome; commit; push.
