"""sandbox_vm.py - the sandbox VM from the PC's side: VMware's vmrun to revert, start and stop it, and the shared
folders to talk to the agent inside it.

No guest login is ever used: a request is a JSON file written to `inbox/<job>/<n>.json`, and the agent in the VM
answers with `outbox/<job>/<n>.json`. Request kinds (the agent's side is ../sandbox/agent/vd_agent.py):
    {"kind": "shell", "cmd": "...", "timeout": 300, "env": {}}   -> {"exit", "stdout", "stderr", "seconds"}
    {"kind": "screenshot"}                                       -> {"png": "<n>.png"}
    {"kind": "record"}                                           -> {"packages", "files", "processes"}
    {"kind": "put-secret", "name": "...", "value": "..."}        -> {"ok": true}
Anything that comes back through outbox is data from an untrusted machine: read, never run.
"""
import json
import re
import subprocess
import time
from pathlib import Path

SNAPSHOT = "clean-base"
HEARTBEAT = "agent-alive"
FRESH = 10  # seconds: the agent touches its heartbeat every 5
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NET_RE = re.compile(r'^\s*ethernet0\.connectionType\s*=\s*"([^"]*)"', re.M)
SANDBOX_VMX = "sandbox.vmx"          # the only VM this code may ever revert, start, stop or talk to
FORBIDDEN_VMS = ("jetomate-prod",)   # the owner's production VM: refused even if a path is mistyped


def run_quiet(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          creationflags=NO_WINDOW, timeout=300)


class Vm:
    def __init__(self, vmrun, vmx, inbox, outbox, runner=run_quiet):
        vmx = Path(vmx)
        if vmx.name.lower() != SANDBOX_VMX or any(f in part.lower() for part in vmx.parts for f in FORBIDDEN_VMS):
            raise ValueError(f"refusing to drive {vmx}: only a VM whose settings file is {SANDBOX_VMX} "
                             "(and not the production VM) may be used for sandbox tests")
        self.vmrun, self.vmx = str(vmrun), vmx
        self.inbox, self.outbox = Path(inbox), Path(outbox)
        self.runner = runner

    def _vmrun(self, *args):
        done = self.runner([self.vmrun, "-T", "ws", *args])
        if done.returncode:
            raise RuntimeError(f"vmrun {args[0]}: {(done.stderr or done.stdout).strip()}")
        return done

    def revert(self):
        return self._vmrun("revertToSnapshot", str(self.vmx), SNAPSHOT)

    def start(self):
        return self._vmrun("start", str(self.vmx), "nogui")

    def stop(self):
        return self._vmrun("stop", str(self.vmx), "hard")

    def network_mode(self):
        """ethernet0's connection type in the .vmx: must be "hostonly" before any test runs."""
        m = NET_RE.search(self.vmx.read_text(encoding="utf-8", errors="replace"))
        return m.group(1).lower() if m else "unknown"

    def wait_ready(self, timeout=180, poll=0.2):
        """True once the agent's heartbeat file is fresh, i.e. the VM booted and the shared folders are mounted."""
        beat = self.outbox / HEARTBEAT
        end = time.monotonic() + timeout
        while True:
            try:
                if time.time() - beat.stat().st_mtime <= FRESH:
                    return True
            except OSError:
                pass
            if time.monotonic() >= end:
                return False
            time.sleep(poll)

    def run_job(self, job, n, request, timeout, poll=0.2):
        """Hands one request to the agent and waits for its answer, or {"error": "timeout"}."""
        folder = self.inbox / job
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f"{n}.json.tmp"
        tmp.write_text(json.dumps(request), encoding="utf-8")
        tmp.replace(folder / f"{n}.json")  # the agent never sees a half-written request
        answer = self.outbox / job / f"{n}.json"
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if answer.exists():
                try:
                    return json.loads(answer.read_text(encoding="utf-8"))
                except ValueError:
                    pass  # still being written
            time.sleep(poll)
        return {"error": "timeout"}
