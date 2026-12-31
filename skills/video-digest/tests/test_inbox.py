"""Links shared from the phone. No network, no downloads, no Claude: fakes stand in for them."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import vd_config  # noqa: E402

vd_config.REPO_ENV = None  # the developer's own .env must not change test results
import inbox  # noqa: E402

NOW = datetime(2026, 12, 31, 4, 0, tzinfo=timezone.utc)
REEL, TUBE = "https://www.instagram.com/reel/AAA/", "https://youtu.be/abcdefghijk"


class Check(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "out"
        env = unittest.mock.patch.dict(os.environ, {"VIDEO_DIGEST_HOME": str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        self.cfg = dict(vd_config.DEFAULTS)
        self.waiting, self.reports, self.reads, self.judged = [], [], [], []
        self.exit, self.output, self.ideas, self.claude_fails, self.n8n_down = {}, "", ["a.json"], None, False

    def call(self, payload, cfg):
        if payload["kind"] == "next":
            return {"links": list(self.waiting)}
        if self.n8n_down:
            raise RuntimeError("cannot reach n8n")
        self.reports.append(payload)
        gone = {r["url"] for r in payload["results"] if r["status"] != "waiting"}
        self.waiting = [u for u in self.waiting if u not in gone]
        return {"ok": True}

    def run_digest(self, urls):
        self.reads.append(urls)
        site = "instagram" if "instagram" in urls[0] else "youtube"
        if not self.exit.get(site):
            for u in urls:
                (_, code), = inbox.group_links([u])
                f = self.root / site / "transcripts" / f"{code}.md"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text("said", encoding="utf-8")
        return self.exit.get(site, 0), self.output

    def judge(self, items, cfg):
        self.judged.append(items)
        for name in self.ideas:
            f = self.root / "proposals" / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("{}", encoding="utf-8")
        if self.claude_fails:
            raise self.claude_fails
        return {"proposals": self.ideas, "why": "You already have this."}

    def send(self, files, cfg):
        for f in files:
            f.unlink()
        return []

    def check(self, now=NOW, busy=False):
        return inbox.cmd_check(self.cfg, now=now, call=self.call, run_digest=self.run_digest, judge=self.judge,
                               send=self.send, busy=lambda: busy)

    def test_nothing_waiting_does_nothing(self):
        self.check()
        self.assertEqual((self.reads, self.judged, self.reports), ([], [], []))

    def test_a_shared_reel_is_read_judged_and_reported_quietly(self):
        self.waiting = [REEL, TUBE]
        self.check()
        self.assertEqual(self.reads, [[REEL], [TUBE]])
        self.assertEqual([i["id"] for i in self.judged[0]], ["AAA", "abcdefghijk"])
        report, = self.reports
        self.assertEqual({r["status"] for r in report["results"]}, {"done"})
        self.assertIn("2 videos. 1 idea is waiting", report["text"])
        self.assertTrue(report["quiet"])
        self.assertEqual(self.waiting, [])

    def test_nothing_new_says_why_out_loud(self):
        self.waiting, self.ideas = [REEL], []
        self.check()
        self.assertIn("nothing new for your notes.\nYou already have this.", self.reports[0]["text"])
        self.assertFalse(self.reports[0]["quiet"])

    def test_a_link_shared_again_is_judged_without_a_new_download(self):
        self.waiting = [REEL]
        self.check()
        self.waiting = [REEL]
        self.check()
        self.assertEqual((len(self.reads), len(self.judged)), (1, 2))

    def test_a_link_that_cannot_be_read_is_reported_once(self):
        self.waiting, self.exit, self.output = [TUBE], {"youtube": 1}, "abcdefghijk: download failed: private video"
        self.check()
        self.assertEqual(self.reports[0]["results"], [{"url": TUBE, "status": "failed", "note": self.output}])
        self.assertEqual((self.judged, self.waiting), ([], []))

    def test_a_login_wall_rests_instagram_for_a_day_and_keeps_the_link(self):
        self.waiting, self.exit = [REEL, TUBE], {"instagram": 3}
        self.check()
        self.assertEqual(self.waiting, [REEL])
        self.assertIn("Instagram wants a login", self.reports[0]["text"])
        self.assertFalse(self.reports[0]["quiet"])
        stays = [r for r in self.reports[0]["results"] if r["status"] == "waiting"]
        self.assertEqual([(r["url"], r["retry_minutes"]) for r in stays], [(REEL, 1440)])
        self.check(now=NOW + timedelta(hours=5))
        self.assertEqual((len(self.reads), len(self.reports)), (2, 2))
        new = "https://www.instagram.com/reel/BBB/"  # shared while Instagram rests
        self.waiting.append(new)
        self.check(now=NOW + timedelta(hours=6))
        self.check(now=NOW + timedelta(hours=7))
        # every check says that they still wait, and until when, without a message
        self.assertEqual([p["text"] for p in self.reports[1:]], ["", "", ""])
        self.assertEqual([[(r["url"], r["status"], r["retry_minutes"]) for r in p["results"]] for p in self.reports[1:]],
                         [[(REEL, "waiting", 19 * 60)],
                          [(REEL, "waiting", 18 * 60), (new, "waiting", 18 * 60)],
                          [(REEL, "waiting", 17 * 60), (new, "waiting", 17 * 60)]])
        self.exit = {}
        self.check(now=NOW + timedelta(hours=25))
        self.assertEqual(self.waiting, [])

    def test_claude_failing_keeps_the_link_then_gives_up(self):
        self.waiting, self.claude_fails = [REEL], RuntimeError("usage limit")
        for n in range(3):
            self.check(now=NOW + timedelta(hours=3 * n))
            self.assertEqual(list((self.root / "proposals").glob("*.json")), [])
        self.check(now=NOW + timedelta(hours=6, minutes=5))
        self.assertEqual((len(self.judged), self.waiting), (3, []))
        self.assertIn("try again in about 2 hours", self.reports[0]["text"])
        self.assertEqual([(r["status"], r.get("retry_minutes")) for p in self.reports for r in p["results"]],
                         [("waiting", 120), ("waiting", 120), ("failed", None)])
        self.assertIn("I stopped trying", self.reports[2]["text"])

    def test_an_expired_login_is_told_once_and_counts_no_try(self):
        self.waiting, self.claude_fails = [REEL], inbox.sb.ClaudeLogin("login over")
        for n in range(4):
            self.check(now=NOW + timedelta(minutes=61 * n))
            self.assertEqual(list((self.root / "proposals").glob("*.json")), [])
        self.check(now=NOW + timedelta(minutes=61 * 3 + 30))  # resting
        self.assertEqual((len(self.judged), self.waiting), (4, [REEL]))
        report, *later = self.reports
        self.assertEqual([p["text"] for p in later], ["", "", ""])
        self.assertTrue(all(r["status"] == "waiting" and r["retry_minutes"] == 60 for p in self.reports for r in p["results"]))
        self.assertIn("claude auth login", report["text"])
        self.assertNotIn("usage limit", report["text"])
        self.assertFalse(report["quiet"])
        self.assertNotIn("claude_tries", inbox.load_state())
        self.claude_fails = None
        self.check(now=NOW + timedelta(hours=6))
        self.assertEqual(self.waiting, [])
        self.waiting, self.claude_fails = [REEL], inbox.sb.ClaudeLogin("login over")
        self.check(now=NOW + timedelta(hours=9))
        self.assertIn("claude auth login", self.reports[-1]["text"])  # it worked in between: told again

    def test_a_lost_report_is_sent_first_next_time_and_nothing_is_judged_twice(self):
        self.waiting, self.n8n_down = [REEL], True
        with self.assertRaises(RuntimeError):
            self.check()
        self.n8n_down = False
        self.check()
        self.assertEqual((len(self.judged), len(self.reports), self.waiting), (1, 1, []))

    def test_a_run_started_by_hand_is_left_alone(self):
        self.waiting = [REEL]
        self.check(busy=True)
        self.output, self.exit = "another video-digest command is already running; wait", {"instagram": 1}
        self.check()
        report, = self.reports
        self.assertEqual((report["text"], self.waiting), ("", [REEL]))
        self.assertEqual([(r["status"], r["retry_minutes"]) for r in report["results"]], [("waiting", 5)])


class Alive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = unittest.mock.patch.dict(os.environ, {"VIDEO_DIGEST_HOME": tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def test_a_failed_sign_of_life_is_logged_once_and_never_raises(self):
        with unittest.mock.patch.object(inbox.sb, "log") as log:
            down = unittest.mock.Mock(side_effect=RuntimeError("cannot reach n8n"))
            inbox.alive({}, call=down)
            inbox.alive({}, call=down)
            self.assertEqual(log.call_count, 1)
            down.assert_called_with({"kind": "alive"}, {}, timeout=10)
            inbox.alive({}, call=unittest.mock.Mock(side_effect=json.JSONDecodeError("x", "", 0)))  # an answer all the same
            inbox.alive({}, call=down)
            self.assertEqual(log.call_count, 2)

    def test_it_goes_on_during_a_long_run_and_stops_with_it(self):
        beats, two = [], threading.Event()

        def alive(cfg):
            beats.append(1)
            if len(beats) == 2:
                two.set()
        with self.assertRaises(KeyError), inbox.keep_alive({}, every=0.01, alive=alive):
            self.assertTrue(two.wait(5))
            raise KeyError
        n = len(beats)
        time.sleep(0.05)
        self.assertEqual(len(beats), n)

    def test_it_is_sent_even_when_another_check_holds_the_lock(self):
        with unittest.mock.patch.object(inbox, "alive") as alive, inbox.vd.one_at_a_time(inbox.inbox_dir()):
            self.assertEqual(inbox.main(["check"]), 0)
        self.assertEqual(alive.call_count, 1)


class Claude(unittest.TestCase):
    def test_the_address_comes_from_the_proposals_address(self):
        self.assertEqual(inbox.webhook({"N8N_WEBHOOK_URL": "https://n/webhook/video-digest/propose"}),
                         "https://n/webhook/video-digest/links")
        self.assertEqual(inbox.webhook({"N8N_WEBHOOK_URL": "https://n/x", "INBOX_WEBHOOK_URL": "https://n/y"}), "https://n/y")

    def test_claude_cannot_send_or_read_secrets(self):
        cfg = {**vd_config.DEFAULTS, "BRAIN_PATH": "/b/Brain/Topics"}
        allowed, denied = inbox.allowed_tools(cfg), inbox.denied_tools()
        self.assertIn('propose --dry-run:*)', allowed)
        self.assertNotIn('propose:*', allowed)
        self.assertIn(inbox.sb.read_path_rule("/b/Brain"), allowed)  # on Windows /b is on the current drive
        self.assertNotIn("WebFetch", allowed)
        self.assertIn("WebFetch", denied)
        self.assertIn("/.env)", denied)

    def test_the_prompt_has_no_open_placeholders(self):
        text = inbox.make_prompt([{"folder": "instagram", "id": "AAA", "url": REEL}], Path("/out"), Path("/b/Brain"))
        for name in ("{SKILL}", "{SCRIPTS}", "{ROOT}", "{TODAY}", "{BRAIN}"):
            self.assertNotIn(name, text)
        self.assertIn(json.dumps(REEL), text)
        self.assertIn("/b/Brain", text)  # it cannot read .env, so it must be told where the notes are

    def test_ranking_follows_claude_then_the_rest(self):
        files = [Path("c.json"), Path("a.json"), Path("b.json")]
        self.assertEqual([f.name for f in inbox.in_order(files, ["b.json", "x"])], ["b.json", "a.json", "c.json"])


if __name__ == "__main__":
    unittest.main()
