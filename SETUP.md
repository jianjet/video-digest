# Setup (about 30 minutes)

**Shortcut:** do step 2 (accept the invite, clone), open Claude Code in the repo folder, and say:
"Read SETUP.md and set me up step by step. Ask me before every install."

## 1. What you need
- **Windows 10 or 11.** Mac and Linux aren't supported yet (the Firefox login path is Windows only). That's a good first pull request.
- **Python 3.12 or newer** (tested on 3.13). Check: `python --version`.
- **Git** and **Claude Code**.
- **Firefox.**
- **ffmpeg** on PATH: `winget install Gyan.FFmpeg`, then open a new terminal. Check: `ffmpeg -version`.
- **A spare Instagram account.** Never your main one: Instagram can ban an account that reads a lot, however slowly.

## 2. Get the code
1. Accept the GitHub invite (email, or github.com/notifications).
2. Clone the repo, for example into `%USERPROFILE%\Documents\video-digest` (cmd):
   ```
   git clone https://github.com/jianjet/video-digest %USERPROFILE%\Documents\video-digest
   ```

## 3. Install
```
python -m pip install -r %USERPROFILE%\Documents\video-digest\requirements.txt
```
Then link the skill into Claude Code. A junction (a folder shortcut) needs no admin rights, and your edits in the repo work straight away:
```
mklink /J "%USERPROFILE%\.claude\skills\video-digest" "%USERPROFILE%\Documents\video-digest\skills\video-digest"
```

## 4. Check it works (no internet needed)
```
cd %USERPROFILE%\Documents\video-digest
python -m unittest discover -s skills/video-digest/tests
```
It should end with `OK`.

## 5. Settings
Copy `.env.example` to `.env` in the same folder (the repo root) and fill it in. `.gitignore` keeps it out of git. `IGDIGEST_SECRET` must match the Header Auth credential on the n8n webhook. Never commit or paste this file.

## 5b. Log in
Open Firefox and log into Instagram with the **spare** account. That's all. The script reads a copy of Firefox's login. It never asks for a password and never logs in by itself.

## 5c. The Telegram approval (n8n)
The two workflows are in `n8n/` as n8n Workflow SDK sources: `approve-brain-note.workflow.ts` and `sandbox-tests.workflow.ts`. Create them in your n8n through the n8n MCP (`create_workflow_from_code`), or copy them from an n8n that already has them (editor → Download, then Import from file). Then, in each:
- on the webhook node pick your Header Auth credential (`X-IGD-Secret`, the same value as `IGDIGEST_SECRET`);
- on every Telegram node pick your bot's credential and set the chat id to yours;
- on every GitHub node pick your credential and set owner and repository to your Brain repo (they say `YOUR_GITHUB_USER` / `YOUR_BRAIN_REPO`);
- activate it. Only one active workflow may use each webhook path (`video-digest/propose`, `video-digest/sandbox`).

Every Approve or Reject is saved as `video-digest/choices/<id>.json` in the Brain repo; that's how later runs learn what you like.

## 6. First run
In Claude Code, from any folder:
```text
/video-digest https://www.instagram.com/reel/<code>/ https://youtu.be/<id>
/video-digest @<creator handle>
```
- On the first run Claude asks what your Brain is for and writes `~/video-digest/goals.md` (the shape is in `goals.example.md`).
- The first speech-to-text downloads about 1 GB of models once.
- Everything it makes goes to `~/video-digest/`. Set `VIDEO_DIGEST_HOME` to use another folder.

## 7. Sandbox tests (optional)
Tools from reels are tried in a throwaway VM, never on this PC. Needs VMware Workstation and an Ubuntu VM called `sandbox` with a snapshot `clean-base`.
1. **Settings** in `.env`: `VM_VMX` (the sandbox `.vmx`), `HOSTONLY_IP` (this PC's address on VMnet1: `ipconfig`, adapter "VMware Network Adapter VMnet1"), `SANDBOX_WEBHOOK_URL` (`https://<your-n8n>/webhook/video-digest/sandbox`), `BRAIN_REPO_URL` (your Brain repo's clone URL), `VM_ANTHROPIC_KEY` (see 5).
2. **Network:** with the VM off, set its network adapter to **Host-only** (VM Settings → Network Adapter). Leave NAT and your other VMs alone. The sandbox's only way out is then the filtering proxy on this PC.
   **Firewall:** host-only still lets the VM reach every service on this PC (file sharing, dev servers). Add a Windows Firewall inbound rule on the VMnet1 adapter that allows only TCP port 3128 (the proxy) from the VM's network and blocks the rest; the live checks scan a few PC ports from the VM to prove it.
3. **Set up the VM once:** start the proxy (`python skills/video-digest/scripts/sandbox_proxy.py --bind <HOSTONLY_IP> --port 3128 --log %USERPROFILE%\video-digest\sandbox\setup-proxy.jsonl`), copy `skills/video-digest/sandbox/agent` into `%USERPROFILE%\video-digest\sandbox\inbox\setup`, point the VM's shared folders `inbox` and `outbox` at `%USERPROFILE%\video-digest\sandbox\inbox` and `...\outbox`, start the VM, and follow `skills/video-digest/sandbox/agent/README.md`. Check that the VM reaches a website but not your router or another VM, then shut it down and retake the snapshot `clean-base`.
4. **Keys for tools** that need one: `%USERPROFILE%\video-digest\sandbox\keys.env`, one `NAME=value` per line (e.g. `HIGGSFIELD_API_KEY=...`). Use separate keys with a small credit limit. Never commit or send this file.
5. **Claude tools** (skills, plugins, MCP servers) are tested with a separate Anthropic API key used only in the VM: create one in the Anthropic console with a low monthly spend limit and put it in `.env` as `VM_ANTHROPIC_KEY`.
6. **Task Scheduler:** two triggers for `pythonw <repo>\skills\video-digest\scripts\sandbox.py check`: at log on with `--logon`, and every 30 minutes. Only when you are logged on, start in the repo folder. `pythonw` opens no window, so `check` and `run` also write to `~/video-digest/sandbox/sandbox.log`.
7. **Claude Code** must be logged in on this PC; tests run it headless (`claude -p`) on your subscription.

## Rules that keep the account alive
- Spare account only. No scripted login.
- Never like, follow, comment or DM from it.
- A login wall or rate limit (exit 3 or 4) stops all Instagram requests. Wait; don't retry the same day.

## Stuck?
- `ffmpeg is not on PATH`: open a new terminal after installing it.
- `no Instagram login in Firefox`: log in with the spare account in Firefox, then rerun.
- Listing or download suddenly fails for everyone: update the tools, `python -m pip install -U yt-dlp gallery-dl`.
