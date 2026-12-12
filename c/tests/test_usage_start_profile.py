"""tools/usage_start_profile.py --prompts: a start profile from a workload of one's own,
such as the agentic coding set in profiles/, instead of the forty ordinary prompts."""
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("usage_start_profile", HERE / "tools" / "usage_start_profile.py")
usp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(usp)

TOOL = {"type": "function", "function": {"name": "read_file", "parameters": {"type": "object"}}}


class LoadRequests(unittest.TestCase):
    def write(self, text):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = Path(d.name, "set.jsonl")
        p.write_text(text, encoding="utf-8")
        return str(p)

    def test_no_file_gives_the_ordinary_prompts(self):
        reqs = usp.load_requests(None)
        self.assertEqual(len(reqs), len(usp.PROMPTS))
        self.assertEqual(reqs[0], {"messages": [{"role": "user", "content": usp.PROMPTS[0]}]})

    def test_a_line_is_a_prompt_or_a_request_with_tools(self):
        conversation = {"messages": [{"role": "user", "content": "fix the bug"},
                                     {"role": "assistant", "content": "",
                                      "tool_calls": [{"id": "c1", "type": "function",
                                                      "function": {"name": "read_file", "arguments": "{}"}}]},
                                     {"role": "tool", "tool_call_id": "c1", "content": "def f(): pass"}],
                        "tools": [TOOL]}
        path = self.write("\n".join(['"Write a test for parse()"', "", "# a comment",
                                     json.dumps(conversation)]) + "\n")
        reqs = usp.load_requests(path)
        self.assertEqual(reqs[0], {"messages": [{"role": "user", "content": "Write a test for parse()"}]})
        self.assertEqual(reqs[1], conversation)

    def test_a_bad_line_is_refused_with_its_number(self):
        bad = ["{not json", json.dumps({"messages": []}), json.dumps({"messages": [{"role": "root", "content": "x"}]}),
               json.dumps({"messages": [{"role": "user", "content": "x"}], "tools": "all"}),
               json.dumps({"messages": [{"role": "user", "content": "x"}], "model": "other"}), "42"]
        for line in bad:
            with self.subTest(line=line), self.assertRaisesRegex(ValueError, "line 2"):
                usp.load_requests(self.write('"ok"\n' + line + "\n"))

    def test_an_empty_or_huge_file_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no requests"):
            usp.load_requests(self.write("# nothing\n"))
        with self.assertRaisesRegex(ValueError, "larger than"):
            usp.load_requests(self.write('"x"\n' * (usp.MAX_PROMPTS_BYTES // 4 + 1)))

    def test_the_agentic_coding_set_loads(self):
        reqs = usp.load_requests(str(HERE / "profiles" / "agentic-coding.jsonl"))
        self.assertGreaterEqual(len(reqs), 30)
        self.assertGreaterEqual(sum(1 for r in reqs if r.get("tools")), 10)
        self.assertTrue(any(m["role"] == "tool" for r in reqs for m in r["messages"]))

    def test_the_agentic_coding_set_renders_in_qwen4s_template(self):
        """Every request reaches the engine as a Qwen4 prompt, tool calls and results included."""
        import sys
        sys.path.insert(0, str(HERE))
        from openai_server import render_chat_qwen4
        for i, req in enumerate(usp.load_requests(str(HERE / "profiles" / "agentic-coding.jsonl"))):
            with self.subTest(request=i):
                prompt = render_chat_qwen4(req["messages"], tools=req.get("tools"))
                self.assertTrue(prompt.endswith("<|im_start|>assistant\n<think>"))
                if req.get("tools"):
                    self.assertIn("<tools>", prompt)


class RequestBody(unittest.TestCase):
    def test_body_carries_the_tools_and_a_seed(self):
        body = usp.request_body("m", 4, {"messages": [{"role": "user", "content": "x"}], "tools": [TOOL]}, 128)
        self.assertEqual((body["model"], body["max_tokens"], body["seed"], body["tools"]), ("m", 128, 4, [TOOL]))
        self.assertTrue(body["enable_thinking"])
        plain = usp.request_body("m", 1, {"messages": [{"role": "user", "content": "x"}]}, 64)
        self.assertNotIn("tools", plain)
        self.assertFalse(plain["enable_thinking"])


class FakeServer:
    def __init__(self, ends):
        self.pid, self.ends, self.calls = 1234, ends, []

    def poll(self):
        return None

    def send_signal(self, sig):
        self.calls.append(("signal", sig))

    def kill(self):
        self.calls.append(("kill",))

    def wait(self, timeout=None):
        self.calls.append(("wait",))
        if timeout is not None and not self.ends:
            raise subprocess.TimeoutExpired("coli", timeout)


class StopServer(unittest.TestCase):
    """Windows has no os.killpg: the profile crashed there at its stop and left the engine running."""

    def test_windows_gets_its_own_group_and_a_ctrl_break(self):
        ctrl_break = getattr(usp.signal, "CTRL_BREAK_EVENT", 1)
        with mock.patch.object(usp.sys, "platform", "win32"), \
             mock.patch.object(usp.subprocess, "CREATE_NEW_PROCESS_GROUP", 512, create=True), \
             mock.patch.object(usp.signal, "CTRL_BREAK_EVENT", ctrl_break, create=True), \
             mock.patch.object(usp.os, "killpg", side_effect=AssertionError("no killpg on Windows"), create=True):
            self.assertEqual(usp.spawn_options(), {"creationflags": 512})
            srv = FakeServer(ends=True)
            usp.stop_server(srv)
            self.assertEqual(srv.calls, [("signal", ctrl_break), ("wait",)])
            stuck = FakeServer(ends=False)
            usp.stop_server(stuck, timeout=1)
            self.assertEqual(stuck.calls, [("signal", ctrl_break), ("wait",), ("kill",), ("wait",)])

    def test_posix_signals_the_group(self):
        # signal.SIGKILL and os.killpg do not exist on Windows, where this test also runs
        with mock.patch.object(usp.sys, "platform", "linux"), \
             mock.patch.object(usp.signal, "SIGKILL", 9, create=True), \
             mock.patch.object(usp.os, "killpg", create=True) as killpg:
            self.assertEqual(usp.spawn_options(), {"start_new_session": True})
            stuck = FakeServer(ends=False)
            usp.stop_server(stuck, timeout=1)
            self.assertEqual([c.args for c in killpg.call_args_list],
                             [(1234, usp.signal.SIGTERM), (1234, 9)])

    def test_a_server_that_already_ended_is_left_alone(self):
        srv = FakeServer(ends=True)
        srv.poll = lambda: 0
        usp.stop_server(srv)
        self.assertEqual(srv.calls, [])


FAKE_COLI = r"""
import json, os, signal, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
port = int(sys.argv[sys.argv.index("--port") + 1])
seen = []

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, obj):
        raw = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(raw))); self.end_headers()
        self.wfile.write(raw)
    def do_GET(self):
        self.reply({"data": [{"id": "fake"}]} if self.path == "/v1/models" else {})
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append({"tools": len(body.get("tools", [])), "messages": len(body["messages"])})
        self.reply({"usage": {"total_tokens": 10}})

def stop(*a):
    with open(os.environ["COLI_USAGE"], "w") as f: json.dump(seen, f)
    with open(os.environ["COLI_VOCAB_USAGE"], "w") as f: f.write("v")
    os._exit(0)

signal.signal(signal.SIGTERM, stop)
HTTPServer(("127.0.0.1", port), H).serve_forever()
"""


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipIf(sys.platform == "win32", "the profile stops its server with a process group signal")
class MainRun(unittest.TestCase):
    """The whole run against a fake server: every workload request is sent with its tools, and
    the history the server writes as it stops becomes the start profile."""

    def run_profile(self, *extra):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        fake = Path(d.name, "fake_coli.py")
        fake.write_text(FAKE_COLI, encoding="utf-8")
        cmd = [sys.executable, str(HERE / "tools" / "usage_start_profile.py"), "--model", d.name,
               "--coli", str(fake), "--port", str(free_port()), *extra]
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        return done, Path(d.name)

    def test_the_agentic_set_reaches_the_server_with_its_tools(self):
        done, out = self.run_profile("--prompts", str(HERE / "profiles" / "agentic-coding.jsonl"))
        self.assertEqual(done.returncode, 0, done.stderr)
        seen = json.loads((out / ".coli_usage.start").read_text())
        expected = usp.load_requests(str(HERE / "profiles" / "agentic-coding.jsonl"))
        self.assertEqual([s["tools"] for s in seen], [len(r.get("tools", [])) for r in expected])
        self.assertTrue((out / ".coli_vocab.start").exists())

    def test_a_bad_workload_stops_before_the_server_starts(self):
        done, out = self.run_profile("--prompts", "/nonexistent/set.jsonl")
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse((out / ".coli_usage.start").exists())


if __name__ == "__main__":
    unittest.main()
