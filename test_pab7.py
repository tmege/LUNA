"""Tests without the model: .venv/bin/python -m unittest"""
import os
import shutil
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import agent
import main
import tools


class Tests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="pab7-test-", dir=tools.HOME)).resolve()
        self.addCleanup(shutil.rmtree, self.d)
        self.ask = mock.Mock(return_value="yes")
        for obj, name, val in ((tools, "BACKUPS", self.d / "backups"), (tools, "NOTES", self.d / "mem/notes.md"),
                               (agent, "SESSIONS", self.d / "sessions"), (tools, "ask", self.ask),
                               (tools, "mode", "default"), (tools, "seen", {}), (tools, "allowed_commands", set())):
            m = mock.patch.object(obj, name, val)
            m.start()
            self.addCleanup(m.stop)

    def test_secrets(self):
        for n in (".env", ".ENV.local", "key.PEM", "id_rsa", "my-passwords.txt"):
            (self.d / n).write_text("SENTINEL")
            with self.assertRaises(tools.Refusal):
                tools.Read(self.d / n)
            self.assertNotIn("SENTINEL", tools.Bash(f"cat '{self.d / n}'"), n)
        (self.d / "Secrets").mkdir()
        (self.d / "Secrets/a.txt").write_text("SENTINEL")
        self.assertNotIn("SENTINEL", tools.Bash(f"cat '{self.d}/Secrets/a.txt'"))
        (self.d / "link.txt").symlink_to(self.d / ".env")
        with self.assertRaises(tools.Refusal):
            tools.Read(self.d / "link.txt")
        self.assertNotIn("SENTINEL", tools.Bash(f"cat '{self.d}/link.txt'"))
        self.assertEqual(tools.Search("sentinel", self.d), "No results.")

    def test_write(self):
        f = self.d / "a.txt"
        tools.Write(f, "one\ntwo\n")
        tools.seen.clear()
        with self.assertRaises(tools.Refusal):
            tools.Write(f, "x")
        tools.Read(f)
        tools.Edit(f, "two", "three")
        self.assertEqual(f.read_text(), "one\nthree\n")
        self.assertEqual([p.read_text() for p in (self.d / "backups").rglob("a.txt")], ["one\ntwo\n"])
        with self.assertRaises(tools.Refusal):
            tools.Write("/tmp/pab7-forbidden", "x")

    def test_permissions(self):
        f = self.d / "b.txt"
        self.ask.return_value = "no"
        for call in (("Write", {"path": f, "content": "x"}), ("Bash", {"command": f"touch {f}"})):
            with self.assertRaises(tools.Rejected):
                tools.call(*call)
        tools.mode = "plan"
        self.ask.return_value = "yes"
        self.assertFalse(tools.call("Write", {"path": f, "content": "x"})[1])
        self.assertFalse(tools.call("Bash", {"command": f"touch {f}"})[1])
        self.assertFalse(f.exists())
        tools.mode = "default"
        self.ask.return_value = "always"
        self.ask.reset_mock()
        tools.Bash("echo hi"), tools.Bash("echo hi"), tools.Write(f, "x"), tools.Write(f, "y")
        self.assertEqual(self.ask.call_count, 2)
        tools.Bash(f"rm {f}"), tools.Bash(f"rm -f {f}"), tools.Bash(f"rm -f {f}")
        self.assertEqual(self.ask.call_count, 5)  # risky commands always ask

    def test_commands(self):
        self.assertIn("hello", tools.Bash("echo hello"))
        self.assertNotIn("Exit code 0", tools.Bash("curl -sS -m 5 https://example.com"))
        with mock.patch.dict(os.environ, {"X_API_KEY": "SENTINEL"}):
            self.assertNotIn("SENTINEL", tools.Bash("env"))
        for c in ("rm a", "echo x > a", "git reset --hard", "find . -delete"):
            self.assertTrue(tools.RISKY.search(c), c)
        self.assertFalse(tools.RISKY.search("ls 2>&1"))

    def test_conversation(self):
        a = agent.Agent()
        for i in range(30):
            a.messages += [{"role": "user", "content": f"q{i}"}, {"role": "tool", "content": "x" * 8000},
                           {"role": "assistant", "content": "r"}]
        a.trim()
        self.assertLessEqual(a.size(), agent.CONFIG["context"] * 3 * 0.4)
        self.assertEqual([m["role"] for m in a.messages[:2]], ["system", "user"])
        a.messages += [{"role": "user", "content": "q"}, {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "LS"}}, {"function": {"name": "Read"}}]}, {"role": "tool", "content": "ok"}]
        a.close_turn()
        self.assertEqual([m["role"] for m in a.messages[-3:]], ["tool", "tool", "assistant"])
        a.save()
        self.assertEqual(a.file.stat().st_mode & 0o777, 0o600)
        b = agent.Agent()
        b.resume(b.sessions()[0][0])
        self.assertEqual(a.messages[1:], b.messages[1:])

    def test_interface(self):
        self.assertEqual(main.split_blocks("a\n\nb"), ("a\n\n", "b"))
        self.assertEqual(main.split_blocks("```\na\n\nb"), ("", "```\na\n\nb"))
        self.assertEqual(main.split_blocks("```\na\n\nb\n```\n\nc"), ("```\na\n\nb\n```\n\n", "c"))
        with main.console.capture() as out:
            main.console.print(main.markdown("1. **Title**\n   Text"))
        self.assertEqual(len(out.get().strip().splitlines()), 2)
        self.assertEqual(str(main.diff_view(tools.make_diff("a\nb\n", "a\nc\n"))),
                         "    1   a\n    2 - b\n    2 + c")

    def test_piped_input(self):
        a, b = socket.socketpair()
        r, w = os.pipe()
        self.addCleanup(a.close), self.addCleanup(b.close), self.addCleanup(os.close, w)
        with a.makefile() as s, mock.patch("sys.stdin", s):
            self.assertFalse(main.has_piped_input(True))
        with os.fdopen(r) as pipe, mock.patch("sys.stdin", pipe):
            self.assertTrue(main.has_piped_input(True))


if __name__ == "__main__":
    unittest.main()
