#!/usr/bin/env python3
"""sandbox.py - test a tool from a reel in a throwaway VM. The procedure Claude follows is in ../SKILL.md, "Sandbox test".

    python sandbox.py check [--logon]   read the queue, pre-check new tools, announce what waits, start approved runs
    python sandbox.py run               test every approved tool, one at a time (started by check)

Design: docs/superpowers/specs/2026-11-29-sandbox-testing-design.md. Nothing is installed on this PC: the VM is
reverted to its clean snapshot before and after every test, and its only way out is the filtering proxy.
"""
import argparse
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain  # noqa: E402
import sandbox_queue as sq  # noqa: E402
import vd_config  # noqa: E402

SELF = Path(__file__).resolve()
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0)


def log(msg):
    if sys.stdout is not None:
        print(msg, flush=True)


def sandbox_dir(cfg):
    return Path(cfg.get("SANDBOX_DIR") or vd_config.home() / "sandbox")


def notify(kind, payload, cfg):
    """One message to the sandbox workflow in n8n, which turns it into Telegram text and buttons."""
    return brain.send({"kind": kind, **payload}, cfg.get("SANDBOX_WEBHOOK_URL"), cfg.get("IGDIGEST_SECRET"))


def precheck(item, cfg):
    """Claude's verdict on a tool before any VM run (built in the pre-check task)."""
    return {"verdict": "needs", "reason": "pre-check not built yet"}


def start_run(cfg):
    """`sandbox.py run` in the background; it takes its own lock, so a second start does nothing."""
    subprocess.Popen([sys.executable, str(SELF), "run"], creationflags=NO_WINDOW | DETACHED, close_fds=True)


def cmd_check(cfg, logon=False, now=None, precheck=precheck, notify=notify, start_run=start_run):
    now = now or datetime.now(timezone.utc)
    base = sandbox_dir(cfg)
    state_dir = base / "state"
    warning = sq.sync_clone(base / "brain-queue", cfg.get("BRAIN_REPO_URL"))
    if warning:
        log(f"queue not refreshed: {warning}")
    items, warnings = sq.load_queue(base / "brain-queue")
    for w in warnings:
        log(f"queue file skipped: {w}")
    states = {}
    for item in items:
        state = sq.read_state(state_dir, item.id)
        if logon:
            state["notified_at"] = None
        if state.get("precheck") is None:
            state["precheck"] = precheck(item, cfg)
        states[item.id] = state
        sq.write_state(state_dir, item.id, state)

    pending = [i for i in items if i.state == "waiting" or (i.state == "approved" and not sq.run_ready(i, now))]
    if any(sq.needs_notice(i, states[i.id], now) for i in pending):
        notify("waiting", {"items": [{"id": i.id, "tool": i.tool, "verdict": states[i.id]["precheck"].get("verdict"),
                                      "reason": states[i.id]["precheck"].get("reason", "")} for i in pending]}, cfg)
        for i in pending:
            states[i.id]["notified_at"] = now.isoformat()
            sq.write_state(state_dir, i.id, states[i.id])
    if any(sq.run_ready(i, now) for i in items):
        start_run(cfg)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="read the queue, pre-check, announce, start approved runs")
    p.add_argument("--logon", action="store_true", help="announce waiting tools again (the logon trigger)")
    a = ap.parse_args(argv)
    cfg = vd_config.load()
    if a.cmd == "check":
        return cmd_check(cfg, logon=a.logon)
    return 2


if __name__ == "__main__":
    sys.exit(main())
