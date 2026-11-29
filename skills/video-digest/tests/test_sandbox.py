"""Sandbox testing: queue, proxy, VM jobs, agent and runs. No network, no VM, no Claude: fakes stand in for them."""
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import vd_config  # noqa: E402

vd_config.REPO_ENV = None  # the developer's own .env must not change test results
import sandbox  # noqa: E402
import sandbox_queue as sq  # noqa: E402

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True, text=True)


class Queue(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        base = Path(self._dir.name)
        self.remote, self.sandbox_dir = base / "brain", base / "sandbox"
        (self.remote / "video-digest" / "test-queue").mkdir(parents=True)
        (self.remote / "README.md").write_text("brain\n", encoding="utf-8")
        git(self.remote, "init", "-q")
        self.commit()
        self.cfg = {**vd_config.DEFAULTS, "SANDBOX_DIR": str(self.sandbox_dir), "BRAIN_REPO_URL": str(self.remote)}
        self.notices, self.prechecked, self.runs = [], [], []

    def commit(self):
        git(self.remote, "add", "-A")
        git(self.remote, "commit", "-qm", "x", "--allow-empty")

    def queue(self, qid, tool="ripgrep", state="waiting", approved_at=None):
        item = {"id": qid, "tool": tool, "link": "https://github.com/BurntSushi/ripgrep", "source": "reel @ 00:10",
                "claim": "searches fast", "install_hints": "apt install ripgrep", "queued_at": NOW.isoformat(),
                "state": state, "approved_at": approved_at}
        (self.remote / "video-digest" / "test-queue" / f"{qid}.json").write_text(json.dumps(item), encoding="utf-8")
        self.commit()

    def check(self, logon=False, now=NOW):
        def precheck(item, cfg):
            self.prechecked.append(item.id)
            return {"verdict": "test", "reason": "looks fine"}
        return sandbox.cmd_check(self.cfg, logon=logon, now=now, precheck=precheck,
                                 notify=lambda kind, payload, cfg: self.notices.append((kind, payload)),
                                 start_run=lambda cfg: self.runs.append(1))

    def test_a_new_item_is_prechecked_once_and_announced_once(self):
        self.queue("q1")
        self.assertEqual(self.check(), 0)
        self.assertEqual(self.prechecked, ["q1"])
        self.assertEqual([k for k, _ in self.notices], ["waiting"])
        self.assertEqual(self.notices[0][1]["items"][0]["tool"], "ripgrep")
        self.assertEqual(self.notices[0][1]["items"][0]["verdict"], "test")
        self.check()
        self.assertEqual(self.prechecked, ["q1"])
        self.assertEqual(len(self.notices), 1)  # silent the second time

    def test_a_newer_item_brings_the_notice_back(self):
        self.queue("q1")
        self.check()
        self.queue("q2", tool="jq")
        self.check()
        self.assertEqual(len(self.notices), 2)
        self.assertEqual({i["id"] for i in self.notices[1][1]["items"]}, {"q1", "q2"})

    def test_logon_announces_again(self):
        self.queue("q1")
        self.check()
        self.check(logon=True)
        self.assertEqual(len(self.notices), 2)

    def test_a_fresh_run_all_starts_the_run(self):
        self.queue("q1", state="approved", approved_at=(NOW - timedelta(hours=2)).isoformat())
        self.check()
        self.assertEqual(self.runs, [1])

    def test_a_run_all_older_than_12_hours_is_asked_again_not_run(self):
        self.queue("q1")
        self.check(now=NOW - timedelta(hours=14))  # announced, then approved an hour later, then the PC was off
        approved = (NOW - timedelta(hours=13)).isoformat()
        self.queue("q1", state="approved", approved_at=approved)
        self.check()
        self.assertEqual(self.runs, [])
        self.assertEqual(len(self.notices), 2)
        self.check()
        self.assertEqual(len(self.notices), 2)  # asked once, not every 30 minutes

    def test_a_broken_file_is_skipped(self):
        self.queue("q1")
        (self.remote / "video-digest" / "test-queue" / "bad.json").write_text("{nope", encoding="utf-8")
        self.commit()
        self.check()
        self.assertEqual(self.prechecked, ["q1"])

    def test_done_items_are_not_read(self):
        done = self.remote / "video-digest" / "test-queue" / "done"
        done.mkdir()
        (done / "old.json").write_text(json.dumps({"id": "old", "tool": "x", "state": "waiting"}), encoding="utf-8")
        self.commit()
        self.check()
        self.assertEqual(self.prechecked, [])
        self.assertEqual(self.notices, [])

    def test_sandbox_settings_have_defaults(self):
        d = vd_config.DEFAULTS
        self.assertEqual((d["SANDBOX_MODEL"], d["SANDBOX_MAX_STEPS"], d["SANDBOX_MAX_MINUTES"], d["PROXY_PORT"]),
                         ("sonnet", "25", "30", "3128"))
        for key in ("VMRUN", "VM_VMX", "SANDBOX_DIR", "SANDBOX_WEBHOOK_URL", "BRAIN_REPO_URL", "VM_ANTHROPIC_KEY"):
            self.assertIn(key, d)

    def test_run_ready(self):
        item = sq.QueueItem(id="a", tool="t", state="approved", approved_at=(NOW - timedelta(hours=11)).isoformat())
        self.assertTrue(sq.run_ready(item, NOW))
        self.assertFalse(sq.run_ready(sq.QueueItem(id="a", tool="t", state="approved",
                                                   approved_at=(NOW - timedelta(hours=12, minutes=1)).isoformat()), NOW))
        self.assertFalse(sq.run_ready(sq.QueueItem(id="a", tool="t"), NOW))


if __name__ == "__main__":
    unittest.main()
