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
import verify


class Tests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="pab7-test-", dir=tools.HOME)).resolve()
        self.addCleanup(shutil.rmtree, self.d)
        self.ask = mock.Mock(return_value="yes")
        for obj, name, val in ((tools, "BACKUPS", self.d / "backups"), (tools, "NOTES", self.d / "mem/notes.md"),
                               (agent, "SESSIONS", self.d / "sessions"), (tools, "ask", self.ask),
                               (tools, "mode", "default"), (tools, "seen", {}), (tools, "changes", []), (tools, "allowed_commands", set())):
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

    def test_media(self):
        import pypdfium2 as pdfium
        image = self.d / "Capture d\u2019écran 10.15\u202fPM.png"
        doc = pdfium.PdfDocument.new()
        doc.new_page(400, 300)
        doc.save(self.d / "scan.pdf")
        doc[0].render(scale=5).to_pil().save(image)
        shot = tools.Read(self.d / "Capture d'écran 10.15 PM.png")  # as the model would type it
        self.assertEqual((len(shot.images), main.summary("Read", shot, True)), (1, "Read image 2000x1500"))
        scan = tools.Read(self.d / "scan.pdf")
        self.assertEqual((len(scan.images), main.summary("Read", scan, True)), (1, "Read 1 of 1 pages"))
        with self.assertRaises(tools.Refusal):
            tools.Read(self.d / "scan.pdf", pages="7")
        (self.d / "bad.png").write_text("no"), (self.d / "bad.pdf").write_text("no")
        for n in ("bad.png", "bad.pdf"):
            self.assertFalse(tools.call("Read", {"path": self.d / n})[1])
        dropped = str(image).replace(" ", "\\ ")
        for line in (f"regarde {dropped}", f"'{image}' ?", f"vois @{dropped} et dis"):
            self.assertEqual(list(main.mentioned(line)), [image], line)
        a = agent.Agent()
        a.messages += [agent.message("user", "q", ["x" * 900_000])]
        self.assertLess(a.size(), 20_000)
        with mock.patch.object(tools, "vision", False):
            self.assertFalse(tools.call("Read", {"path": image})[1])
            with mock.patch("http.client.HTTPConnection"):
                self.assertNotIn("images", a.request(a.messages)[1]["messages"][1])

    def test_undo(self):
        f = self.d / "a.py"
        tools.Write(f, "a = 1\n")
        tools.Edit(f, "1", "2")
        self.assertIn("SYNTAX ERROR", tools.Edit(f, "2", "("))
        tools.undo()
        self.assertEqual(f.read_text(), "a = 2\n")
        tools.undo()
        self.assertEqual(f.read_text(), "a = 1\n")
        f.write_text("mine")
        with self.assertRaises(tools.Refusal):
            tools.undo()
        self.assertEqual(f.read_text(), "mine")
        g = self.d / "g.txt"
        tools.Write(g, "x")
        self.assertEqual(tools.undo(), (g, True))
        self.assertFalse(g.exists())
        self.assertIn("x", [p.read_text() for p in (self.d / "backups").rglob("g.txt")])

    def test_verify(self):
        with mock.patch.object(verify, "SAVED", self.d / "verify.json"):
            p = self.d / "proj"
            (p / "src").mkdir(parents=True), (p / ".git").mkdir()
            self.assertIsNone(verify.find(p / "src/a.py"))
            (p / "test_a.py").write_text("import unittest\n")
            self.assertEqual(verify.find(p / "src/a.py"), (p, "python3 -m unittest"))
            (p / "package.json").write_text('{"scripts": {"test": "vitest"}}')
            self.assertEqual(verify.find(p / "src/a.py"), (p, "CI=1 npm test"))
            verify.remember(p, "exit 1")
            app = main.App()
            f = p / "src/a.py"
            f.write_text("a")
            edits = [(f, None, 0)]
            with main.console.capture():
                self.assertIn("a échoué", app.check(edits, 0))
                self.assertIsNone(app.check(edits, verify.MAX_FIXES))
                verify.remember(p, "pwd")
                self.assertIsNone(app.check(edits, 0))
                self.assertTrue(app.verify)
                self.ask.return_value = "no"
                verify.remember(p, "echo other")
                self.assertIsNone(app.check(edits, 0))
                self.assertFalse(app.verify)

    def test_fix_loop(self):
        """A failing check goes back to the model, which fixes the code."""
        f = self.d / "a.py"
        f.write_text("bad")
        call = lambda name, **a: {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": name, "arguments": {"path": str(f), **a}}}]}
        done = {"role": "assistant", "content": "done"}
        app = main.App()
        answers = iter([call("Read"), call("Edit", old_text="bad", new_text="worse"), done,
                        call("Edit", old_text="worse", new_text="good"), done])
        with mock.patch.object(app, "generate", lambda m: next(answers)), main.console.capture(), \
                mock.patch.object(verify, "find", lambda p: (self.d, "grep good a.py")):
            app.turn("fix it")
        self.assertEqual(f.read_text(), "good")
        self.assertIn("passent", app.agent.messages[-2]["content"])
        self.assertIsNone(next(answers, None))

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
