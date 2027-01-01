"""Sandbox testing: queue, proxy, VM jobs, agent and runs. No network, no VM, no Claude: fakes stand in for them."""
import json
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import vd_config  # noqa: E402

vd_config.REPO_ENV = None  # the developer's own .env must not change test results
import sandbox  # noqa: E402
import sandbox_queue as sq  # noqa: E402
import brain  # noqa: E402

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

    def test_an_expired_login_leaves_the_tool_waiting_without_a_message(self):
        self.queue("q1")

        def no_login(item, cfg):
            return sandbox.precheck(item, cfg, claude=unittest.mock.Mock(side_effect=sandbox.ClaudeLogin("over")))
        self.assertEqual(sandbox.cmd_check(self.cfg, now=NOW, precheck=no_login,
                                           notify=lambda *a: self.notices.append(a), start_run=self.runs.append), 0)
        self.assertEqual((self.notices, self.runs), ([], []))
        self.check()
        self.assertEqual((self.prechecked, [k for k, _ in self.notices]), (["q1"], ["waiting"]))

    def test_a_missing_key_is_named_once_and_the_tool_is_offered_when_it_is_there(self):
        self.queue("q1")

        def check(minutes):
            def precheck(item, cfg):
                self.prechecked.append(item.id)
                return {"verdict": "test", "reason": "looks fine", "keys": ["TOOL_KEY"]}
            sandbox.cmd_check(self.cfg, now=NOW + timedelta(minutes=minutes), precheck=precheck,
                              notify=lambda kind, payload, cfg: self.notices.append((kind, payload)),
                              start_run=lambda cfg: self.runs.append(1))
        check(0)
        check(30)
        (kind, payload), = self.notices  # once, and never filed as a result
        shown = payload["items"][0]
        self.assertEqual((kind, shown["verdict"], shown["keys"]), ("waiting", "needs", []))
        self.assertIn("TOOL_KEY", shown["reason"])
        self.assertIn("keys.env", shown["reason"])
        self.queue("q1", state="approved", approved_at=(NOW + timedelta(minutes=40)).isoformat())  # an old button
        check(45)
        self.assertEqual((len(self.notices), self.runs), (1, []))
        self.queue("q1")
        (self.sandbox_dir / "keys.env").write_text("TOOL_KEY=\n", encoding="utf-8")  # an empty value is no key
        check(60)
        self.assertEqual(len(self.notices), 1)
        (self.sandbox_dir / "keys.env").write_text("TOOL_KEY=x1\n", encoding="utf-8")
        check(90)
        check(120)
        self.assertEqual([p["items"][0]["verdict"] for _, p in self.notices], ["needs", "test"])
        self.assertEqual(self.prechecked, ["q1"])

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


class Proxy(unittest.TestCase):
    """The doorman: everything to the internet is allowed, everything inside the house is refused."""

    def setUp(self):
        import sandbox_proxy
        self.sp = sandbox_proxy
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.log = Path(self._dir.name) / "proxy.jsonl"

    def test_private_and_tailscale_addresses_are_blocked(self):
        for addr in ("10.1.2.3", "172.20.0.1", "192.168.1.1", "127.0.0.1", "169.254.1.1", "100.100.1.1", "::1",
                     "fd00::1", "fe80::1"):
            self.assertTrue(self.sp.is_blocked(addr), addr)
        for addr in ("198.18.0.1", "192.0.0.1", "240.0.0.1", "2606:4700:4700::1111", "2001:db8::1"):
            self.assertTrue(self.sp.is_blocked(addr), addr)  # not global, or IPv6 (a LAN device's global v6)
        for addr in ("1.1.1.1", "140.82.112.3"):
            self.assertFalse(self.sp.is_blocked(addr), addr)

    def exchange(self, request, resolver=None, allow_all=False):
        """Starts an echo server and the proxy on loopback, sends one request, returns (reply bytes, log lines)."""
        import asyncio

        async def scenario():
            async def echo(reader, writer):
                data = await reader.read(100)
                writer.write(b"echo:" + data)
                await writer.drain()
                writer.close()
            echo_srv = await asyncio.start_server(echo, "127.0.0.1", 0)
            port = echo_srv.sockets[0].getsockname()[1]
            proxy = await self.sp.serve("127.0.0.1", 0, self.log)
            pport = proxy.sockets[0].getsockname()[1]
            reader, writer = await asyncio.open_connection("127.0.0.1", pport)
            writer.write(request(port))
            await writer.drain()
            reply = b""
            try:
                while True:
                    chunk = await asyncio.wait_for(reader.read(1000), 2)
                    if not chunk:
                        break
                    reply += chunk
                    if b"echo:" in reply or reply.startswith(b"HTTP/1.1 403"):
                        if b"echo:" in reply or b"\r\n\r\n" in reply:
                            break
            except asyncio.TimeoutError:
                pass
            writer.close()
            proxy.close()
            echo_srv.close()
            await asyncio.sleep(0.05)
            return reply

        patches = []
        if resolver:
            patches.append(unittest.mock.patch.object(self.sp, "resolve", resolver))
        if allow_all:
            patches.append(unittest.mock.patch.object(self.sp, "is_blocked", lambda addr: False))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        reply = asyncio.run(scenario())
        lines = [json.loads(ln) for ln in self.log.read_text(encoding="utf-8").splitlines()] if self.log.exists() else []
        return reply, lines

    def test_a_connect_to_a_home_address_is_refused_and_logged(self):
        reply, lines = self.exchange(lambda port: f"CONNECT 127.0.0.1:{port} HTTP/1.1\r\nHost: x\r\n\r\n".encode())
        self.assertTrue(reply.startswith(b"HTTP/1.1 403"))
        self.assertEqual((lines[0]["allowed"], lines[0]["host"]), (False, "127.0.0.1"))

    def test_a_public_name_pointing_at_a_home_address_is_refused(self):
        async def rebind(host, port):
            return ["127.0.0.1"]
        reply, lines = self.exchange(lambda port: f"CONNECT localtest.me:{port} HTTP/1.1\r\n\r\n".encode(), resolver=rebind)
        self.assertTrue(reply.startswith(b"HTTP/1.1 403"))
        self.assertEqual((lines[0]["host"], lines[0]["addrs"], lines[0]["allowed"]), ("localtest.me", ["127.0.0.1"], False))

    def test_an_allowed_connect_tunnels_and_counts_bytes(self):
        async def public(host, port):
            return ["127.0.0.1"]
        reply, lines = self.exchange(
            lambda port: f"CONNECT example.com:{port} HTTP/1.1\r\n\r\n".encode() + b"hello", resolver=public, allow_all=True)
        self.assertIn(b"200", reply.split(b"\r\n")[0])
        self.assertIn(b"echo:hello", reply)
        self.assertTrue(lines[0]["allowed"])
        self.assertEqual(lines[0]["bytes_up"], 5)

    def test_plain_http_is_forwarded_with_a_relative_path(self):
        async def public(host, port):
            return ["127.0.0.1"]
        reply, lines = self.exchange(
            lambda port: f"GET http://example.com:{port}/x HTTP/1.1\r\nHost: example.com\r\n\r\n".encode(),
            resolver=public, allow_all=True)
        self.assertIn(b"echo:GET /x HTTP/1.1", reply)
        self.assertEqual((lines[0]["method"], lines[0]["allowed"]), ("GET", True))


class Agent(unittest.TestCase):
    """The agent inside the VM, run here with Python standing in for `sudo -u tester bash -lc`."""

    def setUp(self):
        sys.path.insert(0, str(HERE.parent / "sandbox" / "agent"))
        import vd_agent
        self.va = vd_agent
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        base = Path(self._dir.name)
        self.inbox, self.outbox = base / "inbox", base / "outbox"
        self.inbox.mkdir()
        self.outbox.mkdir()
        self.agent = vd_agent.Agent(self.inbox, self.outbox, proxy="http://192.168.56.1:3128",
                                    shell_prefix=[sys.executable, "-c"], secrets_dir=base / "secrets")

    def request(self, n, req, job="j1"):
        folder = self.inbox / job
        folder.mkdir(exist_ok=True)
        (folder / f"{n}.json").write_text(json.dumps(req), encoding="utf-8")

    def answer(self, n, job="j1"):
        return json.loads((self.outbox / job / f"{n}.json").read_text(encoding="utf-8"))

    def test_huge_output_is_capped(self):
        self.request(1, {"kind": "shell", "cmd": "print('x' * 50000)", "timeout": 20})
        self.agent.poll_once()
        got = self.answer(1)
        self.assertEqual((got["exit"], len(got["stdout"])), (0, 20000))

    def test_binary_output_does_not_crash(self):
        self.request(1, {"kind": "shell", "cmd": "import sys; sys.stdout.buffer.write(bytes(range(256)))", "timeout": 20})
        self.agent.poll_once()
        self.assertEqual(self.answer(1)["exit"], 0)

    def test_a_step_over_its_time_is_stopped(self):
        self.request(1, {"kind": "shell", "cmd": "import time; time.sleep(10)", "timeout": 1})
        self.agent.poll_once()
        self.assertEqual(self.answer(1), {**self.answer(1), "exit": None, "error": "timeout"})

    def test_the_proxy_is_in_the_environment(self):
        self.request(1, {"kind": "shell", "cmd": "import os; print(os.environ['https_proxy'], os.environ['FOO'])",
                         "timeout": 20, "env": {"FOO": "bar"}})
        self.agent.poll_once()
        self.assertEqual(self.answer(1)["stdout"].strip(), "http://192.168.56.1:3128 bar")

    def test_a_request_runs_once(self):
        counter = Path(self._dir.name) / "count"
        self.request(1, {"kind": "shell", "cmd": f"open(r'{counter}', 'a').write('x')", "timeout": 20})
        self.agent.poll_once()
        self.agent.poll_once()
        self.assertEqual(counter.read_text(), "x")

    def test_requests_run_in_order(self):
        log = Path(self._dir.name) / "order"
        for n in (2, 10, 1):
            self.request(n, {"kind": "shell", "cmd": f"open(r'{log}', 'a').write('{n},')", "timeout": 20})
        self.agent.poll_once()
        self.assertEqual(log.read_text(), "1,2,10,")

    def test_heartbeat(self):
        self.agent.heartbeat()
        self.assertTrue((self.outbox / "agent-alive").exists())

    def test_put_secret(self):
        self.request(1, {"kind": "put-secret", "name": "HIGGSFIELD_API_KEY", "value": "k-123"})
        self.request(2, {"kind": "put-secret", "name": "../etc/passwd", "value": "x"})
        self.agent.poll_once()
        self.assertEqual(self.answer(1), {"ok": True})
        self.assertEqual((Path(self._dir.name) / "secrets" / "HIGGSFIELD_API_KEY").read_text(), "k-123")
        self.assertIn("error", self.answer(2))

    def test_screenshot_goes_through_the_desktop_portal(self):
        calls = []

        def fake_run(cmd, timeout, env=None):
            calls.append(cmd)
            if "vd_screenshot.py" in " ".join(cmd):
                Path(cmd[-1]).write_bytes(b"\x89PNG\r\n\x1a\n")
            return {"exit": 0, "stdout": "", "stderr": ""}
        self.request(1, {"kind": "screenshot"})
        with unittest.mock.patch.object(self.va, "run", fake_run), \
                unittest.mock.patch.object(self.va, "tester_uid", lambda: 1001):
            self.agent.poll_once()
        self.assertEqual(self.answer(1), {"png": "1.png"})
        self.assertTrue((self.outbox / "j1" / "1.png").read_bytes().startswith(b"\x89PNG"))
        joined = " ".join(" ".join(c) for c in calls)
        self.assertIn("DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus", joined)
        self.assertIn("SetPermission", joined)  # the portal permission, granted before the shot

    def test_file_list_skips_caches(self):
        root = Path(self._dir.name) / "root"
        (root / ".cache").mkdir(parents=True)
        (root / ".cache" / "junk").write_text("x")
        (root / "kept.txt").write_text("hello")
        listed = [p for p, size, mtime in self.va.file_list([root])]
        self.assertEqual(listed, [str(root / "kept.txt")])


class FakeVm:
    """Stands in for sandbox_vm.Vm: answers shell steps, screenshots and records, counts reverts."""

    def __init__(self, mode="hostonly", ready=True, png=None):
        self.mode, self.ready, self.calls, self.jobs = mode, ready, [], []
        self.png, self.job_names, self.numbers = png, [], []

    def network_mode(self):
        return self.mode

    def revert(self):
        self.calls.append("revert")

    def start(self):
        self.calls.append("start")

    def stop(self):
        self.calls.append("stop")

    def wait_ready(self, timeout=180):
        return self.ready

    def run_job(self, job, n, request, timeout):
        self.jobs.append(request)
        self.job_names.append(job)
        self.numbers.append(n)
        if request["kind"] == "record":
            before = not any(r["kind"] == "shell" for r in self.jobs)
            return {"packages": {"apt": ["base 1"] + ([] if before else ["ripgrep 14"]), "pip": [], "npm": [], "snap": []},
                    "files": [["/etc/a", 1, 1]] + ([] if before else [["/usr/bin/rg", 9, 2]]),
                    "processes": ["root init /sbin/init"] + ([] if before else ["tester rgd rgd --serve"])}
        if request["kind"] == "shell":
            return {"exit": 0, "stdout": f"ran {request['cmd']}", "stderr": "", "seconds": 0.1}
        if request["kind"] == "screenshot":
            return {"png": self.png} if self.png else {"error": "screenshot failed"}
        return {"ok": True}


class FakeProxy:
    def __init__(self, log_path):
        self.log_path = Path(log_path)
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_path.write_text(json.dumps({"host": "github.com", "allowed": True}) + "\n"
                                 + json.dumps({"host": "192.168.1.1", "allowed": False}) + "\n", encoding="utf-8")
        self.stopped = False

    def stop(self):
        self.stopped = True


class Run(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        base = Path(self._dir.name)
        self.sandbox_dir, self.results = base / "sandbox", base / "results"
        clone = self.sandbox_dir / "brain-queue"
        (clone / "video-digest" / "test-queue").mkdir(parents=True)
        (clone / "Topics" / "ai").mkdir(parents=True)
        (clone / "Topics" / "ai" / "cli-tools.md").write_text(
            "# CLI tools\nTools for the terminal.\n\n## ripgrep\n- What: fast search\n- Worth trying: try now\n\n## jq\n- What: JSON\n",
            encoding="utf-8")
        git(clone, "init", "-q")
        git(clone, "add", "-A")
        git(clone, "commit", "-qm", "x")
        self.clone = clone
        self.cfg = {**vd_config.DEFAULTS, "SANDBOX_DIR": str(self.sandbox_dir), "RESULTS_DIR": str(self.results),
                    "HOSTONLY_IP": "192.168.56.1", "SANDBOX_MAX_STEPS": "3", "BRAIN_REPO_URL": ""}
        self.notices, self.sent = [], []
        patcher = unittest.mock.patch.object(sandbox, "SETTLE_POLL", 0)  # no 10 s wait for the fake VM's desktop
        patcher.start()
        self.addCleanup(patcher.stop)

    def item(self, qid="q1", tool="ripgrep", verdict="test", keys=(), claude_tool=False):
        item = {"id": qid, "tool": tool, "link": "https://github.com/BurntSushi/ripgrep", "source": "reel @ 00:10",
                "claim": "searches fast", "install_hints": "apt install ripgrep", "state": "approved",
                "approved_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()}
        (self.clone / "video-digest" / "test-queue" / f"{qid}.json").write_text(json.dumps(item), encoding="utf-8")
        sq.write_state(self.sandbox_dir / "state", qid, {"notified_at": None, "precheck": {
            "verdict": verdict, "reason": "", "keys": list(keys), "claude_tool": claude_tool, "plan": ["install", "search"]}})

    def run_all(self, vm, claude=None):
        def default_claude(prompt, cfg, allowed, cwd=None, **kw):
            sandbox.cmd_step(cfg, "sudo apt-get install -y ripgrep", 60, vm=vm)
            sandbox.cmd_step(cfg, "rg --version", 60, vm=vm)
            sandbox.cmd_finish(cfg, "works", "yes", "installs from apt and searches as claimed")
            return "done"
        return sandbox.cmd_run(self.cfg, vm=vm, start_proxy=lambda cfg, log: FakeProxy(log),
                               claude=claude or default_claude,
                               notify=lambda kind, payload, cfg: self.notices.append((kind, payload)),
                               send=lambda payload, cfg: self.sent.append(payload))

    def test_precheck_reads_claudes_json(self):
        reply = 'Looked it up.\n```json\n{"verdict": "test", "reason": "official repo", "keys": [], ' \
                '"claude_tool": false, "red_flags": [], "plan": ["apt install ripgrep"]}\n```'
        got = sandbox.precheck(sq.QueueItem(id="a", tool="ripgrep"), self.cfg, claude=lambda *a, **k: reply)
        self.assertEqual((got["verdict"], got["plan"]), ("test", ["apt install ripgrep"]))

    def test_precheck_carries_the_advice_and_never_guesses_a_yes(self):
        def ask(**answer):
            reply = json.dumps({"verdict": "test", "reason": "x", "red_flags": list("abcde"), **answer})
            got = sandbox.precheck(sq.QueueItem(id="a", tool="x"), self.cfg, claude=lambda *a, **k: reply)
            self.assertEqual(got["red_flags"], ["a", "b", "c"])
            return got["advice"], got["advice_why"]
        self.assertEqual(ask(advice="yes", advice_why="The real tool.\nNo key."), ("yes", "The real tool. No key."))
        self.assertEqual(ask(advice="careful", advice_why="Set a limit.", keys=["K"]), ("careful", "Set a limit."))
        none = ("", "")
        for bad in ({}, {"advice": "sure", "advice_why": "x"}, {"advice": "yes"}, {"advice": ["yes"], "advice_why": "x"},
                    {"advice": "no", "advice_why": " "},
                    {"advice": "yes", "advice_why": "x", "verdict": "needs"}):
            self.assertEqual(ask(**bad), none, bad)
        for key in ({"keys": ["K"]}, {"claude_tool": True}):  # a key costs money: careful at best, always with the reminder
            self.assertEqual(ask(advice="yes", advice_why="Fine.", **key), ("careful", sandbox.KEY_ADVICE))
            self.assertEqual(ask(advice="careful", advice_why="New project.", **key),
                             ("careful", sandbox.KEY_ADVICE + " New project."))
            self.assertEqual(ask(advice="no", advice_why="Fake.", **key), ("no", "Fake."))
        self.assertLessEqual(len(ask(advice="no", advice_why="word " * 100)[1]), 220)

    def test_precheck_gets_the_sandbox_limits_and_not_the_users_pc(self):
        prompts = []
        def claude(prompt, *a, **k):
            prompts.append(prompt)
            return "no idea"
        spec = sandbox.clone_dir(self.cfg) / "Computer.md"
        for text in (None, "# My computer\n## My PC\n- RTX 4070\n## The sandbox\n- 2 cores\n### Disk\n- 50 GB\n## Other\n- printer\n"):
            if text:
                spec.parent.mkdir(parents=True, exist_ok=True)
                spec.write_text(text, encoding="utf-8")
            sandbox.precheck(sq.QueueItem(id="a", tool="x"), self.cfg, claude=claude)
        self.assertIn("processor, memory and disk are unknown", prompts[0])
        self.assertIn("- 2 cores", prompts[1])
        self.assertIn("- 50 GB", prompts[1])
        for private in ("RTX 4070", "printer"):
            self.assertNotIn(private, prompts[1])

    def test_precheck_without_json_needs_a_look(self):
        got = sandbox.precheck(sq.QueueItem(id="a", tool="x"), self.cfg, claude=lambda *a, **k: "no idea")
        self.assertEqual(got["verdict"], "needs")
        self.assertIn("pre-check failed", got["reason"])

    def test_a_missing_key_starts_no_vm_and_keeps_the_tool_queued(self):
        self.item(keys=["HIGGSFIELD_API_KEY"])
        vm = FakeVm()
        self.run_all(vm)
        self.assertEqual((vm.calls, self.notices, self.sent), ([], [], []))
        self.assertNotIn("ran_for", sq.read_state(self.sandbox_dir / "state", "q1"))

    def test_a_test_says_when_it_starts_and_a_lost_receipt_stops_nothing(self):
        self.item()
        vm = FakeVm()
        self.run_all(vm)
        self.assertEqual(self.notices[0], ("started", {"id": "q1", "tool": "ripgrep", "minutes": 50}))
        self.item("q2", tool="jq")
        seen = []

        def notify(kind, payload, cfg):
            seen.append(kind)
            if kind == "started":
                raise RuntimeError("cannot reach n8n")

        def claude(prompt, cfg, allowed, cwd=None, **kw):
            sandbox.cmd_finish(cfg, "works", "yes", "ok")
        self.assertEqual(sandbox.cmd_run(self.cfg, vm=FakeVm(), start_proxy=lambda cfg, log: FakeProxy(log), claude=claude,
                                         notify=notify, send=lambda *a: None), 0)
        self.assertIn("result", seen)

    def test_a_failed_test_is_offered_again_three_times_and_never_starts_itself(self):
        def broken(*a, **k):
            raise RuntimeError("usage limit")

        def check():
            runs, shown = [], []
            sandbox.cmd_check(self.cfg, precheck=None, start_run=runs.append,
                              notify=lambda kind, payload, cfg: shown.append((kind, payload["items"][0]["id"])))
            return runs, shown

        def tap(n):  # Run all: n8n writes a new approval time
            f = self.clone / "video-digest" / "test-queue" / "q1.json"
            item = json.loads(f.read_text(encoding="utf-8"))
            item["queued_at"] = "q"
            item["approved_at"] = (datetime.now(timezone.utc) - timedelta(minutes=30 - n)).isoformat()
            f.write_text(json.dumps(item), encoding="utf-8")
        self.item()
        state = self.sandbox_dir / "state"
        sq.write_state(state, "q1", {**sq.read_state(state, "q1"), "queued_at": "q"})
        tap(0)
        self.run_all(FakeVm(), claude=unittest.mock.Mock(side_effect=sandbox.ClaudeLogin("over")))
        self.assertIn("claude auth login", self.notices[-1][1]["text"])  # and it counts as no try
        for n in range(1, 4):
            tap(n)
            self.run_all(FakeVm(), claude=broken)
            kind, payload = self.notices[-1]
            self.assertEqual((kind, payload["id"], payload["tool"], payload["will_retry"]), ("error", "q1", "ripgrep", False))
            self.assertIn("I ask you again" if n < 3 else "stop offering", payload["text"])
            self.assertEqual(check(), ([], [("waiting", "q1")] if n < 3 else []))
            self.assertEqual(check(), ([], []))

    def test_the_test_prompt_limits_spending(self):
        text = sandbox.test_prompt(sq.QueueItem(id="a", tool="x"), {}, Path("/r"))
        self.assertIn("at most 1 USD", text)
        self.assertIn("Never put a key into a website", text)

    def test_a_vm_on_nat_stops_everything_before_revert(self):
        self.item()
        vm = FakeVm(mode="nat")
        self.assertEqual(self.run_all(vm), 1)
        self.assertEqual(vm.calls, [])
        self.assertEqual(self.notices[0][0], "error")

    def test_a_full_test(self):
        self.item()
        vm = FakeVm()
        self.assertEqual(self.run_all(vm), 0)
        self.assertEqual(vm.calls.count("revert"), 2)  # clean before, clean after
        kind, payload = self.notices[-1]
        self.assertEqual((kind, payload["verdict"], payload["claim"]), ("result", "works", "yes"))
        self.assertIn("github.com", payload["addresses"])
        self.assertIn("192.168.1.1", payload["refused"])
        self.assertTrue(any("rgd" in o for o in payload["oddities"]))  # a process left running
        report = next(self.results.glob("*-ripgrep/report.md")).read_text(encoding="utf-8")
        self.assertIn("ripgrep 14", report)  # package installed, from the before/after diff
        self.assertIn("rg --version", report)
        proposal = self.sent[0]
        self.assertEqual(proposal["origin"], "test")
        self.assertEqual((proposal["action"], proposal["path"]), ("update", "Topics/ai/cli-tools.md"))
        section = proposal["content"].split("## ripgrep")[1].split("## jq")[0]
        self.assertIn("- Tested", section)
        self.assertEqual(len(proposal["base_sha"]), 40)

    def test_the_vm_not_answering_ends_that_tool_and_goes_on(self):
        self.item("q1")
        self.item("q2", tool="jq")
        vm = FakeVm(ready=False)
        self.run_all(vm)
        self.assertEqual([k for k, _ in self.notices], ["started", "error"] * 2)  # a setup problem, not a verdict on the tool
        self.assertIn("VM not answering", self.notices[1][1]["text"])
        self.assertEqual(self.sent, [])  # nothing proposed to the Brain
        self.assertEqual(vm.calls.count("revert"), 4)

    def test_the_step_cap(self):
        self.item()
        vm = FakeVm()
        caps = []

        def greedy(prompt, cfg, allowed, cwd=None, **kw):
            for _ in range(5):
                caps.append(sandbox.cmd_step(cfg, "echo", 10, vm=vm))
            sandbox.cmd_finish(cfg, "partly", "unknown", "ran out of steps")
        self.run_all(vm, claude=greedy)
        self.assertEqual([c.get("error") for c in caps], [None, None, None, "cap", "cap"])

    def test_a_step_with_no_test_running_answers_an_error(self):
        import contextlib
        import io
        out = io.StringIO()
        with unittest.mock.patch.object(vd_config, "load", return_value=self.cfg), contextlib.redirect_stdout(out):
            self.assertEqual(sandbox.main(["step", "--cmd", "echo hi"]), 1)
        self.assertEqual(json.loads(out.getvalue()), {"error": "no sandbox test is running"})

    def test_wait_login(self):
        self.item()
        control = self.clone / "video-digest" / "test-queue" / "control"
        sandbox.write_active(self.cfg, {"id": "q1", "tool": "ripgrep", "job": "j", "steps": 0, "run_dir": str(self.results)})
        polls = []

        def answer_on_second_poll(seconds):
            polls.append(seconds)
            if len(polls) == 2:
                control.mkdir(parents=True, exist_ok=True)
                (control / "q1.json").write_text('{"answer": "continue"}', encoding="utf-8")
        got = sandbox.cmd_wait_login(self.cfg, "ripgrep", notify=lambda *a: self.notices.append(a),
                                     sleep=answer_on_second_poll, limit=60)
        self.assertEqual(got, "continue")
        self.assertEqual(self.notices[0][0], "login")
        self.assertEqual(sandbox.cmd_wait_login(self.cfg, "ripgrep", notify=lambda *a: None, sleep=lambda s: None,
                                                limit=0, control_name="none"), "timeout")


class BootingVm(FakeVm):
    """The desktop is still starting at the first record: gnome-shell only shows up from the second one."""

    def run_job(self, job, n, request, timeout):
        got = super().run_job(job, n, request, timeout)
        if request["kind"] == "record" and sum(1 for r in self.jobs if r["kind"] == "record") > 1:
            got["processes"] = got["processes"] + ["tester gnome-shell /usr/bin/gnome-shell"]
        return got


class FirstLiveRun(Run):
    """What the first real test (ripgrep, 2026-11-30) showed: a lost Telegram result and a noisy odd list."""

    def test_kernel_threads_and_desktop_housekeeping_are_not_changes(self):
        before = {"packages": {}, "files": [], "processes": ["root init /sbin/init"]}
        after = {"packages": {}, "processes": [
            "root init /sbin/init", "root     kworker/0:0-cgr [kworker/0:0-cgroup_release]",
            "root packagekitd /usr/libexec/packagekitd", "tester rgd rgd --serve"],
            "files": [["/home/tester/.local/share/gvfs-metadata/root", 1, 1], ["/var/lib/upower/history.dat", 1, 1],
                      ["/etc/cups/subscriptions.conf", 1, 1], ["/home/tester/.bashrc", 1, 1]]}
        changes = sandbox.diff(before, after)
        self.assertEqual(changes["processes"], ["tester rgd rgd --serve"])
        self.assertEqual(changes["files"], ["/home/tester/.bashrc"])
        self.assertEqual(changes["noise"], 3)

    def test_the_before_record_waits_for_the_desktop(self):
        self.item()
        self.run_all(BootingVm())
        odd = self.notices[-1][1]["oddities"]
        self.assertFalse(any("gnome-shell" in o for o in odd), odd)
        self.assertTrue(any("rgd" in o for o in odd))  # what the tool left running is still reported

    def test_the_telegram_result_is_short_and_cannot_break_telegram_formatting(self):
        self.item()
        many = ["tester svc_%d svc_%d --run" % (i, i) for i in range(30)]

        def lots_left_running(prompt, cfg, allowed, cwd=None, **kw):
            sandbox.cmd_step(cfg, "true", 60, vm=vm)
            sandbox.cmd_finish(cfg, "works", "yes", "EXPORT_SYMBOL_GPL counts match *exactly* " + "x" * 3000)
        vm = FakeVm()
        real = vm.run_job

        def run_job(job, n, request, timeout):
            got = real(job, n, request, timeout)
            if request["kind"] == "record" and any(r["kind"] == "shell" for r in vm.jobs):
                got["processes"] = got["processes"] + many
            return got
        vm.run_job = run_job
        self.run_all(vm, claude=lots_left_running)
        kind, payload = self.notices[-1]
        self.assertEqual(kind, "result")
        self.assertLessEqual(len(payload["oddities"]), 6)
        self.assertIn("more in the report", payload["oddities"][-1])
        self.assertLess(len(payload["summary"]), 1600)
        self.assertEqual(payload["id"], "q1")
        report = next(self.results.glob("*-ripgrep/report.md")).read_text(encoding="utf-8")
        self.assertEqual(report.count("svc_"), 2 * 30 * 2)  # the report keeps all of them, unescaped (changed + odd)

    def test_ids_are_never_escaped(self):
        sent = []
        with unittest.mock.patch.object(sandbox.brain, "send", lambda payload, url, secret: sent.append(payload)):
            sandbox.notify("waiting", {"items": [{"id": "2026_x", "tool": "my_tool", "reason": "a_b"}]}, self.cfg)
            sandbox.notify("result", {"id": "q_1", "summary": "EXPORT_SYMBOL_GPL *exactly* [x] `rg`", "verdict": "works",
                                      "oddities": ["kworker [x]"]}, self.cfg)
        item = sent[0]["items"][0]
        self.assertEqual((item["id"], item["tool"], item["reason"]), ("2026_x", "my\\_tool", "a\\_b"))
        self.assertEqual(sent[1]["id"], "q_1")
        self.assertEqual(sent[1]["summary"], "EXPORT\\_SYMBOL\\_GPL \\*exactly\\* \\[x] \\`rg\\`")
        self.assertEqual(sent[1]["oddities"], ["kworker \\[x]"])
        self.assertEqual(sent[1]["kind"], "result")

    def test_error_notices_are_plain_text_and_left_alone(self):
        sent = []
        with unittest.mock.patch.object(sandbox.brain, "send", lambda payload, url, secret: sent.append(payload)):
            sandbox.notify("error", {"text": "VM_VMX is not set"}, self.cfg)
        self.assertEqual(sent[0]["text"], "VM_VMX is not set")  # n8n sends errors without Markdown

    def test_folders_are_named_by_the_local_day(self):
        utc_evening = datetime(2026, 11, 29, 19, 43, tzinfo=timezone.utc)
        self.assertEqual(sandbox.local_day(utc_evening, tz=timezone(timedelta(hours=8))), "2026-11-30")

    def make_tested_proposal(self, summary, same_source=False):
        self.item()
        if same_source:
            path = self.clone / "video-digest" / "test-queue" / "q1.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["source"] = data["link"]
            path.write_text(json.dumps(data), encoding="utf-8")

        def claude(prompt, cfg, allowed, cwd=None, **kw):
            sandbox.cmd_finish(cfg, "works", "yes", summary)
        self.run_all(FakeVm(), claude=claude)
        return self.sent[0]

    def test_the_tested_proposal_keeps_a_400_character_summary_whole(self):
        summary = "apt installed rg 15.1.0. " * 15 + "On a tiny 5-file folder grep was faster."
        proposal = self.make_tested_proposal(summary)
        self.assertTrue(proposal["summary"].endswith("On a tiny 5-file folder grep was faster."))

    def test_a_very_long_summary_is_cut_at_the_end_of_a_sentence(self):
        proposal = self.make_tested_proposal("Sentence number one is here. " * 100)
        self.assertLessEqual(len(proposal["summary"]), 1500)
        self.assertTrue(proposal["summary"].endswith("is here."), proposal["summary"][-40:])

    def test_the_tested_proposal_lists_a_link_once(self):
        proposal = self.make_tested_proposal("works.", same_source=True)
        self.assertEqual(proposal["sources"], ["https://github.com/BurntSushi/ripgrep"])

    def test_short_text_never_cuts_a_word(self):
        self.assertEqual(sandbox.short_text("one two three four", 9), "one two …")
        self.assertEqual(sandbox.short_text("short", 9), "short")

    def test_the_source_line_names_a_link_once(self):
        self.item()
        path = self.clone / "video-digest" / "test-queue" / "q1.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["source"] = data["link"]
        path.write_text(json.dumps(data), encoding="utf-8")
        self.run_all(FakeVm())
        report = next(self.results.glob("*-ripgrep/report.md")).read_text(encoding="utf-8")
        source_line = next(ln for ln in report.splitlines() if ln.startswith("- Source:"))
        self.assertEqual(source_line, "- Source: https://github.com/BurntSushi/ripgrep")


class ReviewFixesRun(Run):
    """Findings of the final review (C-1, C-2, I-1, I-2, I-3, I-6, I-7, I-10, I-11, I-12)."""

    def active(self, job="j"):
        sandbox.write_active(self.cfg, {"id": "q1", "tool": "ripgrep", "job": job, "steps": 0, "seq": 0,
                                        "run_dir": str(self.results / "run")})

    def test_c1_a_screenshot_name_cannot_leave_the_outbox(self):
        (self.sandbox_dir / "keys.env").write_text("HIGGSFIELD_API_KEY=sekret123\n", encoding="utf-8")
        for evil in ("../../keys.env", str(self.sandbox_dir / "keys.env"), "1.txt"):
            self.active()
            got = sandbox.cmd_screenshot(self.cfg, vm=FakeVm(png=evil))
            self.assertIn("error", got, evil)
            self.assertFalse((self.results / "run" / "screens").exists() and
                             any((self.results / "run" / "screens").iterdir()), evil)

    def test_c1_a_real_png_is_copied(self):
        self.active()
        shot = self.sandbox_dir / "outbox" / "j" / "1.png"
        shot.parent.mkdir(parents=True)
        shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 10)
        got = sandbox.cmd_screenshot(self.cfg, vm=FakeVm(png="1.png"))
        self.assertTrue(Path(got["png"]).read_bytes().startswith(b"\x89PNG"))

    def test_c1_a_file_that_is_not_a_png_is_refused(self):
        self.active()
        fake = self.sandbox_dir / "outbox" / "j" / "1.png"
        fake.parent.mkdir(parents=True)
        fake.write_text("HIGGSFIELD_API_KEY=sekret123", encoding="utf-8")
        self.assertIn("error", sandbox.cmd_screenshot(self.cfg, vm=FakeVm(png="1.png")))

    def test_c2_inbox_and_outbox_are_emptied(self):
        for box in ("inbox", "outbox"):
            old = self.sandbox_dir / box / "old"
            old.mkdir(parents=True)
            (old / "1.json").write_text('{"kind": "put-secret", "value": "sekret123"}', encoding="utf-8")
        self.item()
        self.run_all(FakeVm())
        for box in ("inbox", "outbox"):
            self.assertEqual([p for p in (self.sandbox_dir / box).rglob("*") if p.is_file()], [], box)

    def test_c2_each_run_gets_its_own_job_and_report(self):
        vm = FakeVm()
        self.item()
        self.run_all(vm)
        first = set(vm.job_names)
        self.item()  # Test again, same day, same id
        self.run_all(vm)
        self.assertEqual(len(set(vm.job_names) - first), 1)
        self.assertEqual(len(list(self.results.glob("*-ripgrep*/report.md"))), 2)

    def test_i1_precheck_keeps_only_plain_key_names(self):
        reply = '{"verdict": "test", "reason": "", "keys": ["GOOD_KEY", "bad key", "../X", "lower"], "plan": []}'
        got = sandbox.precheck(sq.QueueItem(id="a", tool="x"), self.cfg, claude=lambda *a, **k: reply)
        self.assertEqual(got["keys"], ["GOOD_KEY"])

    def test_i2_precheck_runs_claude_locked_down_in_an_empty_folder(self):
        seen = {}

        def fake_run(cmd, **kw):
            seen["cmd"], seen["cwd"] = cmd, kw.get("cwd")
            seen["files"] = list(Path(kw["cwd"]).iterdir()) if kw.get("cwd") else None
            return subprocess.CompletedProcess(cmd, 0, '{"verdict": "skip", "reason": "x"}', "")
        with unittest.mock.patch.object(sandbox.subprocess, "run", fake_run):
            sandbox.precheck(sq.QueueItem(id="a", tool="x"), self.cfg)
        cmd = seen["cmd"]
        self.assertIn("--strict-mcp-config", cmd)
        denied = cmd[cmd.index("--disallowedTools") + 1]
        for rule in ("Read", "Bash", "WebFetch(domain:instagram.com)"):
            self.assertIn(rule, denied)
        self.assertEqual(seen["files"], [])  # an empty working folder, not the repo with its .env

    def test_i2_a_test_run_denies_reading_the_sandbox_folder(self):
        self.item()
        seen = {}

        def claude(prompt, cfg, allowed, cwd=None, deny=""):
            seen["deny"] = deny
            sandbox.cmd_finish(cfg, "works", "yes", "ok")
        self.run_all(FakeVm(), claude=claude)
        self.assertIn(sandbox.read_path_rule(self.sandbox_dir), seen["deny"])
        self.assertIn("WebFetch", seen["deny"])

    def test_i3_the_test_prompt_says_single_quotes(self):
        self.assertIn("single quotes", (sandbox.PROMPTS / "test.md").read_text(encoding="utf-8"))

    def test_i6_a_failed_notice_does_not_stop_the_batch_or_repeat_the_test(self):
        self.item("q1")
        self.item("q2", tool="jq")
        vm = FakeVm()

        def failing(kind, payload, cfg):
            raise brain.ProposalError("cannot reach n8n")
        sandbox.cmd_run(self.cfg, vm=vm, start_proxy=lambda cfg, log: FakeProxy(log),
                        claude=lambda *a, **k: sandbox.cmd_finish(self.cfg, "works", "yes", "ok"),
                        notify=failing, send=lambda payload, cfg: None)
        self.assertEqual(vm.calls.count("revert"), 4)  # both tools ran
        self.run_all(vm)
        self.assertEqual(vm.calls.count("revert"), 4)  # neither ran again for the same Run all

    def test_i6_an_approval_in_the_future_is_not_ready(self):
        item = sq.QueueItem(id="a", tool="t", state="approved", approved_at=(NOW + timedelta(hours=1)).isoformat())
        self.assertFalse(sq.run_ready(item, NOW))

    def test_i7_claude_failing_stops_the_batch_without_a_verdict(self):
        self.item("q1")
        self.item("q2", tool="jq")
        vm = FakeVm()

        def limit(*a, **k):
            raise RuntimeError("claude exited 1: usage limit reached")
        self.run_all(vm, claude=limit)
        self.assertEqual(vm.calls.count("revert"), 2)  # q2 never started
        self.assertEqual([k for k, _ in self.notices], ["started", "error"])
        self.assertIn("usage limit", self.notices[1][1]["text"])
        self.assertEqual(self.sent, [])

    def test_i10_parallel_steps_get_different_numbers(self):
        import threading
        import time
        self.cfg["SANDBOX_MAX_STEPS"] = "20"
        self.active()
        vm = FakeVm()
        real = sandbox.read_active

        def slow_read(cfg):
            data = real(cfg)
            time.sleep(0.05)
            return data
        with unittest.mock.patch.object(sandbox, "read_active", slow_read):
            threads = [threading.Thread(target=sandbox.cmd_step, args=(self.cfg, f"echo {i}", 10), kwargs={"vm": vm})
                       for i in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(len(set(vm.numbers)), 4)

    def test_i11_key_values_never_reach_reports_or_telegram(self):
        (self.sandbox_dir / "keys.env").write_text("HIGGSFIELD_API_KEY=sekret123\n", encoding="utf-8")
        self.item(keys=["HIGGSFIELD_API_KEY"])

        def leaky(prompt, cfg, allowed, cwd=None, deny=""):
            sandbox.cmd_step(cfg, "echo sekret123", 10, vm=vm)
            sandbox.cmd_finish(cfg, "works", "yes", "used key sekret123")
        vm = FakeVm()
        self.run_all(vm, claude=leaky)
        run_dir = next(self.results.glob("*-ripgrep*"))
        for f in ("report.md", "steps.jsonl"):
            self.assertNotIn("sekret123", (run_dir / f).read_text(encoding="utf-8"), f)
        self.assertNotIn("sekret123", json.dumps(self.notices))
        self.assertNotIn("sekret123", json.dumps(self.sent))

    def test_i12_ids_with_path_parts_are_refused(self):
        for bad in ("../x", "a/b", "a\\b", "..", ""):
            with self.assertRaises(ValueError, msg=bad):
                sq.QueueItem.from_dict({"id": bad, "tool": "t"})


class ReviewFixesQueue(Queue):
    """I-1, I-8, I-9 on the check side."""

    def check_with(self, verdict="test", keys=(), red_flags=(), now=NOW):
        def precheck(item, cfg):
            self.prechecked.append(item.id)
            return {"verdict": verdict, "reason": "why", "keys": list(keys), "red_flags": list(red_flags)}
        return sandbox.cmd_check(self.cfg, now=now, precheck=precheck,
                                 notify=lambda kind, payload, cfg: self.notices.append((kind, payload)),
                                 start_run=lambda cfg: self.runs.append(1))

    def test_i1_the_waiting_notice_shows_keys_and_red_flags(self):
        self.queue("q1")
        (self.sandbox_dir / "keys.env").parent.mkdir(parents=True, exist_ok=True)
        (self.sandbox_dir / "keys.env").write_text("HIGGSFIELD_API_KEY=x1\n", encoding="utf-8")
        self.check_with(keys=["HIGGSFIELD_API_KEY"], red_flags=["installer pipes a script into sudo"])
        item = self.notices[0][1]["items"][0]
        self.assertEqual((item["keys"], item["red_flags"]), (["HIGGSFIELD_API_KEY"], ["installer pipes a script into sudo"]))

    def test_the_waiting_notice_carries_the_advice_only_when_the_tool_can_run(self):
        extra = {}

        def check(minutes):
            sandbox.cmd_check(self.cfg, now=NOW + timedelta(minutes=minutes), start_run=self.runs.append,
                              precheck=lambda item, cfg: {"verdict": "test", "reason": "r", "keys": ["TOOL_KEY"], **extra},
                              notify=lambda kind, payload, cfg: self.notices.append(payload["items"]))
        self.queue("old")  # a pre-check saved before there was advice
        check(0)
        extra = {"advice": "careful", "advice_why": "Use a key with a low limit."}
        self.queue("new")
        check(30)
        self.assertTrue(all(i["advice"] == i["advice_why"] == "" for i in self.notices[-1]))  # the key is missing
        (self.sandbox_dir / "keys.env").write_text("TOOL_KEY=x1\n", encoding="utf-8")
        check(60)
        self.assertEqual({i["id"]: (i["advice"], i["advice_why"]) for i in self.notices[-1]},
                         {"old": ("", ""), "new": ("careful", "Use a key with a low limit.")})

    def test_i8_test_again_brings_the_notice_and_a_new_precheck_back(self):
        self.queue("q1")
        self.check_with()
        item = json.loads((self.remote / "video-digest" / "test-queue" / "q1.json").read_text(encoding="utf-8"))
        item["queued_at"] = (NOW + timedelta(days=1)).isoformat()  # re-queued by Test again
        (self.remote / "video-digest" / "test-queue" / "q1.json").write_text(json.dumps(item), encoding="utf-8")
        self.commit()
        self.check_with(now=NOW + timedelta(days=1))
        self.assertEqual(self.prechecked, ["q1", "q1"])
        self.assertEqual(len([k for k, _ in self.notices if k == "waiting"]), 2)

    def test_i9_untestable_items_are_filed_once(self):
        self.queue("q1")
        self.check_with(verdict="needs")
        self.check_with(verdict="needs", now=NOW + timedelta(minutes=30))
        filed = [p for k, p in self.notices if k == "result"]
        self.assertEqual(len(filed), 1)
        self.assertEqual((filed[0]["id"], filed[0]["verdict"]), ("q1", "needs"))
        self.assertIn("why", filed[0]["summary"])


class VmJobs(unittest.TestCase):
    def setUp(self):
        import sandbox_vm
        self.sv = sandbox_vm
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        base = Path(self._dir.name)
        self.inbox, self.outbox, self.vmx = base / "inbox", base / "outbox", base / "sandbox.vmx"
        self.inbox.mkdir()
        self.outbox.mkdir()
        self.vmx.write_text('displayName = "sandbox"\nethernet0.connectionType = "hostonly"\n', encoding="utf-8")
        self.calls = []
        self.vm = sandbox_vm.Vm("vmrun.exe", self.vmx, self.inbox, self.outbox,
                                runner=lambda cmd: self.calls.append(cmd) or subprocess.CompletedProcess(cmd, 0, "", ""))

    def agent(self, answer):
        """A fake in-VM agent: answers the first request file it sees."""
        import threading
        import time

        def loop():
            for _ in range(100):
                for req in self.inbox.glob("*/*.json"):
                    out = self.outbox / req.parent.name / req.name
                    out.parent.mkdir(exist_ok=True)
                    out.write_text(json.dumps(answer(json.loads(req.read_text(encoding="utf-8")))), encoding="utf-8")
                    return
                time.sleep(0.05)
        t = threading.Thread(target=loop, daemon=True)
        t.start()
        return t

    def test_only_the_sandbox_vm_can_be_driven(self):
        base = Path(self._dir.name)
        for other in (base / "jetomate-prod" / "jetomate-prod.vmx", base / "3d-printer-store" / "3d-printer-store.vmx",
                      base / "jetomate-prod" / "sandbox.vmx", base / "x.vmx"):
            with self.assertRaises(ValueError, msg=str(other)):
                self.sv.Vm("vmrun.exe", other, self.inbox, self.outbox, runner=lambda cmd: None)

    def test_vmrun_arguments(self):
        self.vm.revert()
        self.vm.start()
        self.vm.stop()
        self.assertEqual(self.calls, [
            ["vmrun.exe", "-T", "ws", "revertToSnapshot", str(self.vmx), "clean-base"],
            ["vmrun.exe", "-T", "ws", "start", str(self.vmx), "nogui"],
            ["vmrun.exe", "-T", "ws", "stop", str(self.vmx), "hard"]])

    def test_network_mode(self):
        self.assertEqual(self.vm.network_mode(), "hostonly")
        self.vmx.write_text('ethernet0.connectionType = "nat"\n', encoding="utf-8")
        self.assertEqual(self.vm.network_mode(), "nat")

    def test_a_job_gets_the_agents_answer(self):
        self.agent(lambda req: {"exit": 0, "stdout": req["cmd"].upper(), "stderr": ""})
        got = self.vm.run_job("j1", 1, {"kind": "shell", "cmd": "echo hi", "timeout": 5}, timeout=5)
        self.assertEqual(got["stdout"], "ECHO HI")
        self.assertTrue((self.inbox / "j1" / "1.json").exists())
        self.assertFalse(list(self.inbox.glob("j1/*.tmp")))

    def test_no_answer_is_a_timeout(self):
        import time
        started = time.monotonic()
        self.assertEqual(self.vm.run_job("j1", 1, {"kind": "shell", "cmd": "x"}, timeout=0.5), {"error": "timeout"})
        self.assertLess(time.monotonic() - started, 2)

    def test_wait_ready_needs_a_fresh_heartbeat(self):
        import os
        import time
        beat = self.outbox / "agent-alive"
        beat.write_text("x", encoding="utf-8")
        old = time.time() - 60
        os.utime(beat, (old, old))
        self.assertFalse(self.vm.wait_ready(timeout=0.3))
        beat.write_text("y", encoding="utf-8")
        self.assertTrue(self.vm.wait_ready(timeout=0.3))


class LogFile(unittest.TestCase):
    """Task Scheduler starts check with pythonw: no console, so the log must also land in a file."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.cfg = {"SANDBOX_DIR": str(self.dir)}

    def tearDown(self):
        sandbox.LOG_FILE = None

    def test_log_lines_go_to_the_sandbox_log_with_a_time(self):
        sandbox.LOG_FILE = self.dir / "sandbox.log"
        sandbox.log("hello")
        line = sandbox.LOG_FILE.read_text(encoding="utf-8").strip()
        self.assertTrue(line.endswith("hello"))
        self.assertRegex(line, r"^\d{4}-\d\d-\d\dT")

    def test_a_big_log_is_rolled_over(self):
        sandbox.LOG_FILE = self.dir / "sandbox.log"
        sandbox.LOG_FILE.write_bytes(b"x" * (sandbox.LOG_MAX + 1))
        sandbox.log("fresh")
        self.assertTrue((self.dir / "sandbox.log.old").exists())
        self.assertIn("fresh", sandbox.LOG_FILE.read_text(encoding="utf-8"))

    def test_a_crash_in_check_is_logged_not_lost(self):
        def boom(cfg, logon=False):
            raise OSError("disk gone")
        with unittest.mock.patch.object(sandbox.vd_config, "load", lambda: self.cfg), \
                unittest.mock.patch.object(sandbox, "cmd_check", boom):
            self.assertEqual(sandbox.main(["check"]), 1)
        self.assertIn("disk gone", (self.dir / "sandbox.log").read_text(encoding="utf-8"))


class ClaudeBin(unittest.TestCase):
    """npm installs claude as a .cmd shim: Python cannot start it, and cmd.exe would re-parse every argument."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.native = self.dir / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"

    def test_a_cmd_shim_is_followed_to_the_native_exe(self):
        self.native.parent.mkdir(parents=True)
        self.native.write_bytes(b"MZ")
        got = sandbox.claude_bin({}, which=lambda _: str(self.dir / "claude.CMD"), windows=True)
        self.assertEqual(Path(got), self.native)

    def test_a_shim_without_the_exe_is_refused(self):
        with self.assertRaises(RuntimeError):
            sandbox.claude_bin({}, which=lambda _: str(self.dir / "claude.cmd"), windows=True)

    def test_claude_bin_setting_wins_and_an_exe_is_used_as_is(self):
        exe = str(self.dir / "claude.exe")
        self.assertEqual(sandbox.claude_bin({"CLAUDE_BIN": exe}, which=lambda _: None, windows=True), exe)

    def test_missing_claude_is_a_clear_error(self):
        with self.assertRaises(RuntimeError):
            sandbox.claude_bin({}, which=lambda _: None, windows=True)

    def test_other_systems_use_what_is_on_the_path(self):
        self.assertEqual(sandbox.claude_bin({}, which=lambda _: "/usr/bin/claude", windows=False), "/usr/bin/claude")

    def test_a_failed_claude_shows_the_real_error_and_only_a_login_error_is_one(self):
        warning = "Warning: this sign-in may have ended. If requests are refused, run claude auth login"
        cases = {"Failed to authenticate: this login reached its time limit and cannot be renewed.": True,
                 "Not logged in \u00b7 Please run /login": True, "OAuth token has expired": True,
                 "You've hit your usage limit \u00b7 resets 5pm": False, "API Error: 529 overloaded": False}
        for said, login in cases.items():
            done = subprocess.CompletedProcess([], 1, said, warning)
            with unittest.mock.patch.object(sandbox, "claude_bin", lambda cfg: "claude"), \
                    unittest.mock.patch.object(sandbox.subprocess, "run", lambda cmd, done=done, **kw: done), \
                    self.assertRaises(RuntimeError) as got:
                sandbox.run_claude("hi", {}, "Read")
            self.assertEqual(isinstance(got.exception, sandbox.ClaudeLogin), login, said)
            self.assertIn(said, str(got.exception))

    def test_run_claude_starts_the_resolved_exe(self):
        seen = {}

        def fake_run(cmd, **kw):
            seen["cmd"] = cmd
            return subprocess.CompletedProcess(cmd, 0, "ok", "")
        with unittest.mock.patch.object(sandbox, "claude_bin", lambda cfg: r"C:\x\claude.exe"), \
                unittest.mock.patch.object(sandbox.subprocess, "run", fake_run):
            self.assertEqual(sandbox.run_claude("hi", {}, "Read"), "ok")
        self.assertEqual(seen["cmd"][0], r"C:\x\claude.exe")


if __name__ == "__main__":
    unittest.main()
