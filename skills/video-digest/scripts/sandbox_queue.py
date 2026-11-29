"""sandbox_queue.py - the list of tools waiting for a sandbox test.

The list lives in the Brain repo, `video-digest/test-queue/<id>.json`, one file per tool; n8n writes it (Test in
sandbox, Run all, Test again) and moves finished items to `test-queue/done/`. The PC only reads it, from its own clone
under the sandbox folder, never from the Obsidian vault. What the PC learns about an item (the pre-check, when it was
last announced) stays in `<sandbox>/state/<id>.json`.
"""
import json
import re
import subprocess
from dataclasses import dataclass, field, fields
from datetime import datetime, timedelta, timezone
from pathlib import Path

QUEUE_DIR = "video-digest/test-queue"
RUN_WINDOW = timedelta(hours=12)  # a Run all tap older than this is asked again
CLOCK_SLACK = timedelta(minutes=5)  # n8n's clock may run a little ahead of this PC's
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")  # ids become file names: no path parts
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class QueueItem:
    id: str
    tool: str
    link: str = ""
    source: str = ""
    claim: str = ""
    install_hints: str = ""
    queued_at: str = ""
    state: str = "waiting"  # waiting | approved
    approved_at: str | None = None
    extra: dict = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, data):
        names = {f.name for f in fields(cls)} - {"extra"}
        known = {k: data[k] for k in names if k in data}
        if not ID_RE.match(str(known.get("id") or "")) or ".." in str(known.get("id")):
            raise ValueError(f"bad id {known.get('id')!r}: letters, digits, dot, dash and underscore only")
        if not str(known.get("tool") or "").strip():
            raise ValueError("needs a tool")
        return cls(**known, extra={k: v for k, v in data.items() if k not in names})


def parse_time(value):
    if not value:
        return None
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def load_queue(clone):
    """The items waiting or approved in the clone -> (items, warnings). done/ and control/ are not items."""
    items, warnings = [], []
    folder = Path(clone) / QUEUE_DIR
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not a JSON object")
            items.append(QueueItem.from_dict(data))
        except (OSError, ValueError) as exc:
            warnings.append(f"{f.name}: {exc}")
    return items, warnings


def git(repo, *args):
    return subprocess.run(["git", *(["-C", str(repo)] if repo else []), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", creationflags=NO_WINDOW)


def sync_clone(clone, repo_url):
    """Clones the Brain repo once, then fast-forwards it. Returns a warning, or None when it is up to date."""
    clone = Path(clone)
    if not (clone / ".git").exists():
        if not repo_url:
            return "BRAIN_REPO_URL is not set in .env"
        clone.parent.mkdir(parents=True, exist_ok=True)
        done = git(None, "clone", "-q", str(repo_url), str(clone))
    else:
        done = git(clone, "pull", "-q", "--ff-only")
    return None if done.returncode == 0 else (done.stderr or done.stdout).strip()


def run_ready(item, now):
    """Approved by a Run all tap that is less than 12 hours old."""
    approved = parse_time(item.approved_at)
    return item.state == "approved" and approved is not None and -CLOCK_SLACK <= now - approved <= RUN_WINDOW


def read_state(state_dir, item_id):
    try:
        return json.loads((Path(state_dir) / f"{item_id}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"precheck": None, "notified_at": None}


def write_state(state_dir, item_id, state):
    Path(state_dir).mkdir(parents=True, exist_ok=True)
    (Path(state_dir) / f"{item_id}.json").write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def needs_notice(item, state, now):
    """Waiting and not announced yet; or approved too long ago and not asked again since the approval."""
    notified = parse_time(state.get("notified_at"))
    if item.state == "waiting":
        return notified is None
    if item.state == "approved" and not run_ready(item, now):
        approved = parse_time(item.approved_at)
        return notified is None or (approved is not None and notified < approved)
    return False
