# Sandbox VM agent

Runs inside the sandbox VM (Ubuntu). The PC never logs into the VM: it drops a request file into the shared `inbox`
folder, and `vd_agent.py` writes the answer to `outbox` (protocol in `../../scripts/sandbox_vm.py`).

| File | What it is |
|---|---|
| `vd_agent.py` | The agent: runs commands as `tester` with the proxy set, screenshots, before/after records, secrets for one test |
| `vd_screenshot.py` | Screenshot through the GNOME desktop portal (Ubuntu 26.04 runs Wayland only and refuses other screenshot tools) |
| `vd-agent.service` | systemd unit that starts it at boot |
| `setup_vm.sh` | One-time setup: proxy settings, packages, Node.js 20, user `tester`, autologin, shared folders, the service |

One-time setup, step by step: SETUP.md, section "Sandbox". In short:
1. VM off: its network set to host-only; the filtering proxy started on the PC.
2. Copy this folder into the sandbox `inbox` as `setup/`, start the VM, open a terminal in it and mount the shared
   folders once by hand: `sudo mkdir -p /mnt/hgfs && sudo vmhgfs-fuse .host:/ /mnt/hgfs -o allow_other`.
3. `sudo bash /mnt/hgfs/inbox/setup/setup_vm.sh <PC host-only address>`; run the checks it prints.
4. Shut the VM down and retake the snapshot `clean-base`.

Never put a password, cookie or the user's own key in the VM. Secrets for a test arrive as `put-secret` requests into
`/run/vd-secrets` (memory only) and vanish when the VM is reverted.
