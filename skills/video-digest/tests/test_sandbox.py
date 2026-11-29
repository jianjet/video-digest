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
        for addr in ("1.1.1.1", "140.82.112.3", "2606:4700:4700::1111"):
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

    def test_file_list_skips_caches(self):
        root = Path(self._dir.name) / "root"
        (root / ".cache").mkdir(parents=True)
        (root / ".cache" / "junk").write_text("x")
        (root / "kept.txt").write_text("hello")
        listed = [p for p, size, mtime in self.va.file_list([root])]
        self.assertEqual(listed, [str(root / "kept.txt")])


class FakeVm:
    """Stands in for sandbox_vm.Vm: answers shell steps, screenshots and records, counts reverts."""

    def __init__(self, mode="hostonly", ready=True):
        self.mode, self.ready, self.calls, self.jobs = mode, ready, [], []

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
        if request["kind"] == "record":
            before = sum(1 for r in self.jobs if r["kind"] == "record") == 1
            return {"packages": {"apt": ["base 1"] + ([] if before else ["ripgrep 14"]), "pip": [], "npm": [], "snap": []},
                    "files": [["/etc/a", 1, 1]] + ([] if before else [["/usr/bin/rg", 9, 2]]),
                    "processes": ["root init /sbin/init"] + ([] if before else ["tester rgd rgd --serve"])}
        if request["kind"] == "shell":
            return {"exit": 0, "stdout": f"ran {request['cmd']}", "stderr": "", "seconds": 0.1}
        if request["kind"] == "screenshot":
            return {"error": "screenshot failed"}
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

    def item(self, qid="q1", tool="ripgrep", verdict="test", keys=(), claude_tool=False):
        item = {"id": qid, "tool": tool, "link": "https://github.com/BurntSushi/ripgrep", "source": "reel @ 00:10",
                "claim": "searches fast", "install_hints": "apt install ripgrep", "state": "approved",
                "approved_at": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()}
        (self.clone / "video-digest" / "test-queue" / f"{qid}.json").write_text(json.dumps(item), encoding="utf-8")
        sq.write_state(self.sandbox_dir / "state", qid, {"notified_at": None, "precheck": {
            "verdict": verdict, "reason": "", "keys": list(keys), "claude_tool": claude_tool, "plan": ["install", "search"]}})

    def run_all(self, vm, claude=None):
        def default_claude(prompt, cfg, allowed, cwd=None):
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

    def test_precheck_without_json_needs_a_look(self):
        got = sandbox.precheck(sq.QueueItem(id="a", tool="x"), self.cfg, claude=lambda *a, **k: "no idea")
        self.assertEqual(got["verdict"], "needs")
        self.assertIn("pre-check failed", got["reason"])

    def test_a_missing_key_needs_it_and_starts_no_vm(self):
        self.item(keys=["HIGGSFIELD_API_KEY"])
        vm = FakeVm()
        self.run_all(vm)
        self.assertEqual(vm.calls, [])
        self.assertEqual(self.notices[0][0], "result")
        self.assertEqual(self.notices[0][1]["verdict"], "needs")
        self.assertIn("HIGGSFIELD_API_KEY", self.notices[0][1]["summary"])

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
        self.assertEqual((proposal["action"], proposal["path"]), ("update", "Topics/ai/cli-tools.md"))
        section = proposal["content"].split("## ripgrep")[1].split("## jq")[0]
        self.assertIn("- Tested", section)
        self.assertEqual(len(proposal["base_sha"]), 40)

    def test_the_vm_not_answering_ends_that_tool_and_goes_on(self):
        self.item("q1")
        self.item("q2", tool="jq")
        vm = FakeVm(ready=False)
        self.run_all(vm)
        results = [p for k, p in self.notices if k == "result"]
        self.assertEqual([(r["tool"], r["verdict"]) for r in results], [("ripgrep", "broken"), ("jq", "broken")])
        self.assertIn("VM not answering", results[0]["summary"])
        self.assertEqual(vm.calls.count("revert"), 4)

    def test_the_step_cap(self):
        self.item()
        vm = FakeVm()
        caps = []

        def greedy(prompt, cfg, allowed, cwd=None):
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


if __name__ == "__main__":
    unittest.main()
