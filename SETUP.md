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
The workflows are in `n8n/` as n8n Workflow SDK sources: `approve-brain-note.workflow.ts`, `sandbox-tests.workflow.ts` and `link-inbox.workflow.ts` (step 8). Create them in your n8n through the n8n MCP (`create_workflow_from_code`, without the `import` line), or copy them from an n8n that already has them (editor → Download, then Import from file). Then, in each:
- on the webhook node pick your Header Auth credential (`X-IGD-Secret`, the same value as `IGDIGEST_SECRET`);
- on every Telegram node pick your bot's credential and set the chat id to yours. To find it: send your bot any message, then open `https://api.telegram.org/bot<your bot token>/getUpdates` in a browser and copy the number after `"chat":{"id":`. If that page answers `409 Conflict`, another workflow is already reading the bot's messages (a Telegram Trigger): switch it off for a minute and reload;
- on every GitHub node pick your credential and set owner and repository to your Brain repo (they say `YOUR_GITHUB_USER` / `YOUR_BRAIN_REPO`);
- activate it. Only one active workflow may use each webhook path (`video-digest/propose`, `video-digest/sandbox`, `video-digest/links`).

Every Approve or Reject is saved as `video-digest/choices/<id>.json` in the Brain repo; that's how later runs learn what you like.

## 6. First run
In Claude Code, from any folder:
```text
/video-digest https://www.instagram.com/reel/<code>/ https://youtu.be/<id>
/video-digest @<creator handle>
```
- On the first run Claude asks what your Brain is for and writes `~/video-digest/goals.md` (the shape is in `goals.example.md`).
- What you care about can live in the Brain itself: an `Interests.md` at the root of the Brain repo, one interest per line (`- **ai**: AI tools, models, prompting`). When it exists, it is used instead of the Areas in goals.md.
- So can your computer: a `Computer.md` at the root of the Brain repo, in your own words, with a `## My PC` part (graphics card and its memory, processor, memory) and a `## Sandbox` part (the VM's cores, memory, disk). Tools are then judged against it; without it Claude says your specs are unknown.
- The first speech-to-text downloads about 1 GB of models once.
- Everything it makes goes to `~/video-digest/`. Set `VIDEO_DIGEST_HOME` to use another folder.

## 7. Sandbox tests (optional)
Tools from reels are tried in a throwaway VM, never on this PC. Needs VMware Workstation and an Ubuntu VM (tested with Ubuntu 26.04) whose settings file is named exactly **`sandbox.vmx`**: the scripts refuse to start, stop or revert any other VM, so your other VMs are safe even from a typo in `.env`. It needs a snapshot named `clean-base` (taken in step 3).
1. **Settings** in `.env` (the first four are required; the rest show their defaults):
   ```
   VM_VMX=C:\Users\<you>\Documents\Virtual Machines\sandbox\sandbox.vmx
   HOSTONLY_IP=192.168.171.1
   SANDBOX_WEBHOOK_URL=https://<your-n8n>/webhook/video-digest/sandbox
   BRAIN_REPO_URL=https://github.com/<you>/<your-brain-repo>.git
   VM_ANTHROPIC_KEY=
   # VMRUN=C:\Program Files\VMware\VMware Workstation\vmrun.exe
   # CLAUDE_BIN=            (empty: found on PATH)
   # SANDBOX_MODEL=sonnet
   # SANDBOX_MAX_STEPS=25
   # SANDBOX_MAX_MINUTES=30
   # PROXY_PORT=3128
   # SANDBOX_DIR=           (default %USERPROFILE%\video-digest\sandbox)
   # RESULTS_DIR=           (default %USERPROFILE%\video-digest\test-results)
   ```
   `HOSTONLY_IP` is this PC's address on VMnet1: run `ipconfig` and look under "VMware Network Adapter VMnet1". `VM_ANTHROPIC_KEY` is only needed for testing Claude tools (see 5).
2. **VM settings** (VM off, VM Settings in VMware):
   - **Network Adapter → Host-only.** Leave NAT and your other VMs alone. The sandbox's only way out is then the filtering proxy on this PC.
   - **Options → Shared Folders → Always enabled.** Add two folders: `inbox` → `%USERPROFILE%\video-digest\sandbox\inbox` and `outbox` → `%USERPROFILE%\video-digest\sandbox\outbox` (create both folders first). This is how the PC and the VM talk; the PC never logs into the VM.
   - **Options → Guest Isolation:** drag and drop and copy/paste off.

   **Firewall:** host-only still lets the VM reach every service on this PC (file sharing, dev servers). In a cmd window opened **as administrator**, allow only the proxy port from the VM's network and block the rest. Replace `192.168.171.0/24` with your VMnet1 network (your `HOSTONLY_IP` with the last number set to 0, then `/24`). UDP 67 stays open so the VM can get its address:
   ```
   netsh advfirewall firewall add rule name="video-digest sandbox: proxy only" dir=in action=allow protocol=TCP localport=3128 remoteip=192.168.171.0/24
   netsh advfirewall firewall add rule name="video-digest sandbox: block TCP" dir=in action=block protocol=TCP localport=1-3127,3129-65535 remoteip=192.168.171.0/24
   netsh advfirewall firewall add rule name="video-digest sandbox: block UDP" dir=in action=block protocol=UDP localport=1-66,68-65535 remoteip=192.168.171.0/24
   ```
   The checks in step 3 try a few PC ports from the VM to prove it.
3. **Set up the VM once:** start the proxy (`python skills/video-digest/scripts/sandbox_proxy.py --bind <HOSTONLY_IP> --port 3128 --log %USERPROFILE%\video-digest\sandbox\setup-proxy.jsonl`), copy `skills/video-digest/sandbox/agent` into `%USERPROFILE%\video-digest\sandbox\inbox\setup`, start the VM, and follow `skills/video-digest/sandbox/agent/README.md`. The setup script creates a user `tester` with no password, logs it in automatically and turns the screen lock off: you never need to type a password in the VM. Check that the VM reaches a website but not your router or another VM, then stop the proxy, shut the VM down and take the snapshot `clean-base` (VM → Snapshot → Take Snapshot).
4. **Keys for tools** that need one: `%USERPROFILE%\video-digest\sandbox\keys.env`, one `NAME=value` per line (e.g. `HIGGSFIELD_API_KEY=...`). Use separate keys with a small credit limit. Never commit or send this file.
5. **Claude tools** (skills, plugins, MCP servers) are tested with a separate Anthropic API key used only in the VM: create one in the Anthropic console with a low monthly spend limit and put it in `.env` as `VM_ANTHROPIC_KEY`.
6. **Task Scheduler:** two triggers for `pythonw <repo>\skills\video-digest\scripts\sandbox.py check`: at log on with `--logon`, and every 30 minutes. Only when you are logged on, start in the repo folder. `pythonw` opens no window, so `check` and `run` also write to `~/video-digest/sandbox/sandbox.log`.
7. **Claude Code** must be logged in on this PC; tests run it headless (`claude -p`) on your subscription.

## 8. Share videos from your iPhone (optional)
Share → your shortcut → the PC reads the video → Telegram asks you to approve what is new. Each video uses some of your Claude plan.
1. **n8n:** create a data table `video_digest_links` with the string columns `url`, `status`, `note`, then the workflow `link-inbox.workflow.ts` (step 5c), and activate it.
2. **PC:** a Task Scheduler task that runs `pythonw <repo>\skills\video-digest\scripts\inbox.py check` every 5 minutes, only when you are logged on. In a cmd window, with your own paths:
   ```
   schtasks /create /tn "video-digest inbox (every 5 min)" /sc minute /mo 5 /tr "\"C:\path\to\pythonw.exe\" \"C:\path\to\video-digest\skills\video-digest\scripts\inbox.py\" check"
   ```
   It opens no window; it writes to `~/video-digest/inbox/inbox.log`.
3. **iPhone:** in Shortcuts make a new shortcut, and in its details turn on **Show in Share Sheet** for URLs and text. Two actions:
   - **Get Contents of URL:** `https://<your-n8n>/webhook/video-digest/links`, method POST, header `X-IGD-Secret` with the value of `IGDIGEST_SECRET`, request body JSON with one text field `url` = Shortcut Input.
   - **Show Notification:** Contents of URL.

With the PC off, links wait until it is on again.

## Rules that keep the account alive
- Spare account only. No scripted login.
- Never like, follow, comment or DM from it.
- A login wall or rate limit (exit 3 or 4) stops all Instagram requests. Wait; don't retry the same day.

## Stuck?
- `ffmpeg is not on PATH`: open a new terminal after installing it.
- `no Instagram login in Firefox`: log in with the spare account in Firefox, then rerun.
- Listing or download suddenly fails for everyone: update the tools, `python -m pip install -U yt-dlp gallery-dl`.
