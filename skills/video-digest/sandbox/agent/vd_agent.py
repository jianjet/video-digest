#!/usr/bin/env python3
"""vd_agent.py - runs inside the sandbox VM (Ubuntu) as a systemd service. Python standard library only.

It reads requests the PC drops into the shared `inbox` folder and writes each answer to `outbox` (the PC's side is
scripts/sandbox_vm.py). Commands run as the unprivileged user `tester` (who may sudo, since installs need it), with the
filtering proxy in their environment: the VM has no other way out. The agent never reads anything outside inbox, and
every request is answered once.

    python3 vd_agent.py --inbox /mnt/hgfs/inbox --outbox /mnt/hgfs/outbox --proxy http://<PC host-only ip>:3128
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

CAP = 20000            # characters kept of stdout and of stderr
BEAT_EVERY = 5         # seconds between heartbeats
SHELL = ["sudo", "-u", "tester", "-H", "bash", "-lc"]
SECRET_NAME = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
FILE_ROOTS = ["/home", "/etc", "/usr/local", "/opt", "/var/lib", "/srv", "/root"]
SKIP_PARTS = {".cache", "__pycache__", "node_modules", ".npm", ".git", "proc", "sys", "dev", "hgfs"}
SKIP_PREFIX = ("/var/lib/apt/lists", "/var/lib/dpkg", "/var/lib/systemd", "/home/tester/work")
SHOT_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vd_screenshot.py")
# GNOME on Wayland (Ubuntu 26.04) refuses screenshots from background programs; the desktop portal allows them once
# this permission exists in tester's session. Granting it again is harmless.
GRANT = ["busctl", "--user", "call", "org.freedesktop.impl.portal.PermissionStore",
         "/org/freedesktop/impl/portal/PermissionStore", "org.freedesktop.impl.portal.PermissionStore", "SetPermission",
         "sbssas", "screenshot", "true", "screenshot", "", "1", "yes"]


def tester_uid():
    import pwd
    return pwd.getpwnam("tester").pw_uid


def text(data):
    return data.decode("utf-8", errors="replace")[:CAP]


def run(cmd, timeout, env=None):
    """Runs one command; returns {"exit", "stdout", "stderr", "seconds"}, or exit None and "error": "timeout"."""
    started = time.monotonic()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                            start_new_session=(os.name != "nt"))
    try:
        out, err = proc.communicate(timeout=timeout)
        result = {"exit": proc.returncode}
    except subprocess.TimeoutExpired:
        if os.name != "nt":
            try:
                os.killpg(proc.pid, signal.SIGKILL)  # the whole group: an installer's children too
            except ProcessLookupError:
                pass
        else:
            proc.kill()
        out, err = proc.communicate()
        result = {"exit": None, "error": "timeout"}
    return {**result, "stdout": text(out), "stderr": text(err), "seconds": round(time.monotonic() - started, 1)}


def lines_of(cmd):
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=120)
        return [ln for ln in done.stdout.decode("utf-8", "replace").splitlines() if ln.strip()]
    except (OSError, subprocess.TimeoutExpired):
        return []


def file_list(roots):
    """[path, size, mtime] for every file under roots, caches and the test's own work folder left out."""
    found = []
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
            dirnames[:] = [d for d in dirnames if d not in SKIP_PARTS]
            if str(dirpath).replace("\\", "/").startswith(SKIP_PREFIX):
                dirnames[:] = []
                continue
            for name in filenames:
                p = os.path.join(dirpath, name)
                try:
                    st = os.lstat(p)
                except OSError:
                    continue
                found.append([p, st.st_size, int(st.st_mtime)])
    return sorted(found)


def record():
    return {"packages": {"apt": lines_of(["dpkg-query", "-W", "-f=${Package} ${Version}\n"]),
                         "pip": lines_of(["python3", "-m", "pip", "list", "--format=freeze"]),
                         "npm": lines_of(["npm", "ls", "-g", "--depth=0", "--parseable"]),
                         "snap": lines_of(["snap", "list"])},
            "files": file_list(FILE_ROOTS),
            "processes": lines_of(["ps", "-eo", "user,comm,args", "--no-headers"])}


class Agent:
    def __init__(self, inbox, outbox, proxy, shell_prefix=SHELL, secrets_dir="/run/vd-secrets"):
        self.inbox, self.outbox = Path(inbox), Path(outbox)
        self.proxy, self.shell_prefix, self.secrets = proxy, list(shell_prefix), Path(secrets_dir)

    def heartbeat(self):
        self.outbox.mkdir(parents=True, exist_ok=True)
        (self.outbox / "agent-alive").write_text(str(time.time()), encoding="utf-8")

    def env(self, extra=None):
        env = dict(os.environ)
        for name in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "npm_config_proxy",
                     "npm_config_https_proxy"):
            env[name] = self.proxy
        env["no_proxy"] = env["NO_PROXY"] = "localhost,127.0.0.1"
        env.update({str(k): str(v) for k, v in (extra or {}).items()})
        return env

    def handle(self, req, folder, n):
        kind = req.get("kind")
        if kind == "shell":
            return run(self.shell_prefix + [str(req.get("cmd", ""))], float(req.get("timeout", 300)),
                       self.env(req.get("env")))
        if kind == "screenshot":
            uid = tester_uid()
            session = ["sudo", "-u", "tester", "env", f"XDG_RUNTIME_DIR=/run/user/{uid}",
                       f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{uid}/bus"]
            run(session + GRANT, 15)
            tmp = os.path.join(tempfile.gettempdir(), f"vd-shot-{os.getpid()}-{n}.png")  # /tmp in the VM
            done = run(session + ["python3", SHOT_SCRIPT, tmp], 30)
            png = folder / f"{n}.png"
            if os.path.exists(tmp):
                folder.mkdir(parents=True, exist_ok=True)
                shutil.move(tmp, png)
                return {"png": png.name}
            return {"error": f"screenshot failed: {done.get('stderr', '')[-300:]}"}
        if kind == "record":
            return record()
        if kind == "put-secret":
            name = str(req.get("name", ""))
            if not SECRET_NAME.match(name):
                return {"error": "bad secret name"}
            self.secrets.mkdir(parents=True, exist_ok=True)
            target = self.secrets / name
            target.write_text(str(req.get("value", "")), encoding="utf-8")
            os.chmod(target, 0o600)
            if os.name != "nt" and os.geteuid() == 0:
                import pwd
                user = pwd.getpwnam("tester")
                os.chown(self.secrets, user.pw_uid, user.pw_gid)
                os.chown(target, user.pw_uid, user.pw_gid)
            return {"ok": True}
        return {"error": f"unknown kind {kind!r}"}

    def poll_once(self):
        """Answers every request that has no answer yet, job by job, in number order."""
        for folder in sorted(p for p in self.inbox.iterdir() if p.is_dir()) if self.inbox.is_dir() else []:
            requests = sorted((p for p in folder.glob("*.json") if p.stem.isdigit()), key=lambda p: int(p.stem))
            out_folder = self.outbox / folder.name
            for req_file in requests:
                answer = out_folder / req_file.name
                if answer.exists():
                    continue
                try:
                    req = json.loads(req_file.read_text(encoding="utf-8"))
                    result = self.handle(req, out_folder, req_file.stem) if isinstance(req, dict) else {
                        "error": "not a JSON object"}
                except ValueError as exc:
                    result = {"error": f"bad request: {exc}"}
                except Exception as exc:  # one broken request must not stop the agent
                    result = {"error": f"{type(exc).__name__}: {exc}"}
                out_folder.mkdir(parents=True, exist_ok=True)
                tmp = out_folder / f"{req_file.stem}.json.tmp"
                tmp.write_text(json.dumps(result), encoding="utf-8")
                tmp.replace(answer)
                self.heartbeat()

    def serve(self):
        last = 0.0
        while True:
            if time.monotonic() - last >= BEAT_EVERY:
                self.heartbeat()
                last = time.monotonic()
            try:
                self.poll_once()
            except OSError:
                pass  # shared folder briefly gone (VM resuming): try again
            time.sleep(0.5)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--inbox", default="/mnt/hgfs/inbox")
    ap.add_argument("--outbox", default="/mnt/hgfs/outbox")
    ap.add_argument("--proxy", required=True)
    a = ap.parse_args(argv)
    Agent(a.inbox, a.outbox, a.proxy).serve()


if __name__ == "__main__":
    main()
