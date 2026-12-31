"""vd_config.py - video-digest settings: real environment variables, then <output folder>/.env, then <repo>/.env.

The usual place is the repo root (beside .env.example); .gitignore keeps it out of git, because it holds the webhook
secret. A .env in the output folder (VIDEO_DIGEST_HOME, else IG_DIGEST_HOME, else ~/video-digest) overrides it, and a
value already set in the environment always wins.
"""
import os
from pathlib import Path

DEFAULTS = {
    "ASR_ENGINE": "sensevoice",       # sensevoice | qwen3 (qwen3's model folder must be downloaded first)
    "SCENE_THRESHOLD": "0.30",         # how big a picture change counts as a new scene
    "FRAME_EVERY_SEC": "3",            # a coverage frame this often, even when nothing changes
    "MAX_FRAMES": "20",                # frames kept per reel for Claude to look at
    "MAX_FRAMES_LONG": "60",           # frames kept for a video over 10 minutes (YouTube and the like)
    "FRAME_WIDTH": "1080",             # small on-screen text stays readable at full reel width
    "MIN_WORDS_PER_MIN": "40",         # below this, a transcript is labelled unreliable
    "BRAIN_PATH": "",                  # the Topics folder inside the vault, e.g. C:/Users/<you>/Documents/Brain/Topics
    "N8N_WEBHOOK_URL": "",             # https://<your-n8n-domain>/webhook/video-digest/propose
    "IGDIGEST_SECRET": "",             # the X-IGD-Secret header value
    # links shared from the phone (inbox.py)
    "INBOX_WEBHOOK_URL": "",           # empty: N8N_WEBHOOK_URL with /links instead of /propose
    "INBOX_MODEL": "opus",             # judges what is new; the cards of 3 or more videos go to Sonnet subagents
    "INBOX_MAX_MINUTES": "45",         # minutes for Claude per batch
    # sandbox testing (sandbox.py)
    "VMRUN": r"C:\Program Files\VMware\VMware Workstation\vmrun.exe",
    "VM_VMX": "",                      # the sandbox VM's .vmx file
    "SANDBOX_DIR": "",                 # default: <output folder>/sandbox (queue clone, state, inbox, outbox, keys.env)
    "SANDBOX_WEBHOOK_URL": "",         # https://<your-n8n-domain>/webhook/video-digest/sandbox
    "BRAIN_REPO_URL": "",              # the Brain repo, cloned read-only for the test queue
    "VM_ANTHROPIC_KEY": "",            # VM-only Anthropic API key with a spend cap; only for testing Claude tools
    "CLAUDE_BIN": "",                  # empty: found on PATH (npm's claude.cmd is followed to its claude.exe)
    "SANDBOX_MODEL": "sonnet",        # the model for the pre-check and for driving a test
    "SANDBOX_MAX_STEPS": "25",         # commands per test
    "SANDBOX_MAX_MINUTES": "30",       # minutes per test
    "PROXY_PORT": "3128",              # the filtering proxy, on the host-only adapter
    "HOSTONLY_IP": "",                 # this PC's address on the VM's host-only network (VMnet1); the proxy binds there
    "RESULTS_DIR": "",                 # default: <output folder>/test-results
}
ENGINES = ("sensevoice", "qwen3")
REPO_ENV = Path(__file__).resolve().parents[3] / ".env"  # scripts -> video-digest -> skills -> repo root; tests set None


def home():
    return Path(os.environ.get("VIDEO_DIGEST_HOME") or os.environ.get("IG_DIGEST_HOME") or Path.home() / "video-digest")


def read_env_file(path):
    """KEY=VALUE lines; # comments and blank lines ignored; surrounding quotes stripped. A missing file is empty."""
    values = {}
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (FileNotFoundError, PermissionError, IsADirectoryError):
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def load(root=None):
    """All settings as strings: environment > root/.env > repo .env > defaults."""
    root = Path(root) if root else home()
    repo = read_env_file(REPO_ENV) if REPO_ENV else {}
    merged = {**DEFAULTS, **repo, **read_env_file(root / ".env")}
    for key in set(merged) | set(DEFAULTS):
        if os.environ.get(key):
            merged[key] = os.environ[key]
    return merged


def get(key, root=None):
    return load(root).get(key, DEFAULTS.get(key, ""))


def number(key, root=None, cast=float):
    value = get(key, root)
    try:
        return cast(value)
    except (TypeError, ValueError):
        return cast(DEFAULTS[key])


def engine(root=None):
    value = get("ASR_ENGINE", root).strip().lower()
    if value not in ENGINES:
        raise ValueError(f"ASR_ENGINE must be one of {', '.join(ENGINES)}, not {value!r}")
    return value
