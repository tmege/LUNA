"""Tests without the model: .venv/bin/python -m unittest"""
import datetime
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

import agent
import data
import export
import main
import tools
import verify
import voice


# Luna can run these tests itself, inside its own sandbox, which cannot contain another one.
NESTED = subprocess.run(["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)", "/usr/bin/true"],
                        capture_output=True).returncode != 0
sandbox = unittest.skipIf(NESTED, "already inside a sandbox")


class Tests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="luna-test-", dir=tools.BASE)).resolve()
        self.addCleanup(shutil.rmtree, self.d)
        self.ask = mock.Mock(return_value="yes")
        for obj, name, val in ((tools, "BACKUPS", self.d / "backups"), (tools, "NOTES", self.d / "mem/notes.md"),
                               (agent, "SESSIONS", self.d / "sessions"), (tools, "ask", self.ask),
                               (tools, "mode", "manual"), (tools, "seen", {}), (tools, "roots", [self.d]), (tools, "readable", set()), (tools, "changes", []), (data, "results", {}), (data, "last", 0), (tools, "allowed_commands", set()), (export, "REGION", "eu")):
            m = mock.patch.object(obj, name, val)
            m.start()
            self.addCleanup(m.stop)

    @sandbox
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

    @sandbox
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
        tools.mode = "manual"
        self.ask.return_value = "always"
        self.ask.reset_mock()
        tools.Bash("echo hi"), tools.Bash("echo hi"), tools.Write(f, "x"), tools.Write(f, "y")
        self.assertEqual(self.ask.call_count, 2)
        tools.Bash(f"rm {f}"), tools.Bash(f"rm -f {f}"), tools.Bash(f"rm -f {f}")
        self.assertEqual(self.ask.call_count, 5)  # risky commands always ask

    @sandbox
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
        a.messages.append({"role": "tool", "content": "RESULT 7\nx\n1"})
        a.save(), b.resume(a.file)
        self.assertIn("RESULT 8", tools.Data(sql="SELECT 1"))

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

    @sandbox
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
                self.assertIn("failed", app.check(edits, 0))
                self.assertIsNone(app.check(edits, verify.MAX_FIXES))
                verify.remember(p, "pwd")
                self.assertIsNone(app.check(edits, 0))
                self.assertTrue(app.verify)
                self.ask.return_value = "no"
                verify.remember(p, "echo other")
                self.assertIsNone(app.check(edits, 0))
                self.assertFalse(app.verify)

    @sandbox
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
        self.assertIn("tests pass", app.agent.messages[-2]["content"])
        self.assertIsNone(next(answers, None))

    def test_numbers(self):
        def read(*texts):
            return data.convert(list(texts), range(len(texts)), "c")
        D = Decimal
        self.assertEqual(read("1 234,56 €", "-12,5", "(3,00)", "4,10-", "7")[1],
                         [D("1234.56"), D("-12.5"), D("-3.00"), D("-4.10"), D("7")])
        self.assertEqual(read("1\u202f234,56", "1.234,56", "10,00")[1], [D("1234.56"), D("1234.56"), D("10")])
        self.assertEqual(read("1,234.56", "12.50")[1], [D("1234.56"), D("12.50")])
        self.assertTrue(read("1.234", "5.678")[3])  # ambiguous
        self.assertEqual(read("01230", "75001")[0], "VARCHAR")
        self.assertIn("unreadable", read("1,00", "2,00", "3,00", "4,00", "5,00", "n/a")[3][0])
        self.assertIn("several units", read("1 €", "2 $")[3][0])
        self.assertEqual(str(read("05/12/2026", "31/01/2026")[1][0]), "2026-12-05")

    @sandbox
    def test_data(self):
        f = self.d / "ventes.csv"
        f.write_bytes("Ventes 2026\n\nDate;Client;Catégorie;Montant HT\n05/01/2026;Léa;Table;1 234,56 €\n"
                      "06/01/2026;Léa;Chaise;0,10\n07/02/2026;Max;Table;0,20\n07/02/2026;Max;Table;0,20\n"
                      ";Total;;1 235,06\n".encode("cp1252"))
        info = tools.Data([f])
        self.assertIn("montant_ht (number", info)
        self.assertIn("line(s) 8 look like totals", info)
        self.assertIn("1 exact duplicate", info)
        r = tools.Data([f], "SELECT sum(montant_ht) FROM data WHERE _line NOT IN (8)")
        self.assertIn("\n1235.06\n", r)
        self.assertIn("unless the query excludes", r)
        self.assertIn("ARE COUNTED in this result", tools.Data([f], "SELECT sum(montant_ht) FROM data"))
        self.assertIn("\n0.30", tools.Data(sql="SELECT 0.1 + 0.2"))
        self.assertTrue(tools.Data(sql="SELECT round(35603.9512::DOUBLE, 2)").rstrip().endswith("35603.95"))
        self.assertIn("0.333333 (unrounded)", tools.Data(sql="SELECT 1::DOUBLE / 3"))
        for bad in ("DROP TABLE data", "SELECT 1; SELECT 2", "COPY data TO '/tmp/x'", "SELECT * FROM read_text('/etc/hosts')",
                    f"SELECT * FROM '{f}'", "SET lock_configuration=false"):
            with self.assertRaises(tools.Refusal, msg=bad):
                tools.Data([f], bad)
        (self.d / "secret.csv").write_text("a;b\n1;2\n")
        with self.assertRaises(tools.Refusal):
            tools.Data([self.d / "secret.csv"])

    def test_unverified(self):
        known = ["RESULT\nt\n137046.94\n42620.46", "taux 20%"]
        self.assertEqual(data.unverified("Total : 137 046,94 € en 2026, dont 42 620 € le 05/12/2026 (20 %)", known), [])
        self.assertEqual(data.unverified("Total : 136 893,00 €", known), ["136 893,00"])
        calls = [{"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "Data", "arguments": {"sql": "SELECT 1275.50 / 1.20"}}}]}]
        self.assertEqual(data.unverified("÷ 1,20 = 1 275,50", data.sources(calls)), ["1 275,50"])

    def test_export(self):
        src = self.d / "a.csv"
        src.write_text("nom;montant;jour\nLéa;1 234,50;05/01/2026\n=1+1;0,10;06/01/2026\n", encoding="utf-8")
        sql = 'SELECT nom AS "Nom", montant AS "Montant HT", jour AS "Jour" FROM data'
        for ext in ("csv", "xlsx"):
            out = self.d / f"b.{ext}"
            self.assertIn("SAVED 2 rows", tools.Data([src], sql, save_to=str(out)))
            back = tools.Data([out], 'SELECT sum(montant_ht), max(jour) FROM data')  # read back
            self.assertIn("1234.60 | 2026-01-06", back)
        self.assertIn("'=1+1", (self.d / "b.csv").read_text(encoding="utf-8-sig"))
        with self.assertRaises(tools.Refusal):
            tools.Data([src], sql, save_to=str(src))
        pdf = self.d / "r.pdf"
        n = data.last - 3  # first export
        with mock.patch.object(tools, "suspicious", lambda t: []):
            tools.PDF(str(pdf), f"# Été 2026 ✅\n\nBonjour **Léa**\n\n{{{{result {n}}}}}\n\n- a\n  - b\n\n1. c\n\n> d\n\n```\ne\n```")
        text = tools.Read(pdf)
        self.assertIn("Été 2026", text)
        self.assertIn("1 234,50", " ".join(text.replace("\u00a0", " ").split()))
        with self.assertRaises(tools.Refusal):
            tools.PDF(str(pdf), "{{result 99}}")
        self.ask.return_value = "no"
        with self.assertRaises(tools.Rejected):
            tools.PDF(str(pdf), "autre")
        self.assertEqual(tools.undo(), (pdf, True))
        self.assertFalse(pdf.exists())

    @sandbox
    def test_installed_packages(self):
        """Python's own secrets.py is not a secret, a project's secrets.py is."""
        for d in ("node_modules/x", "src"):
            (self.d / d).mkdir(parents=True)
            (self.d / d / "secrets.py").write_text("SENTINEL")
        self.assertIn("SENTINEL", tools.Bash(f"cat {self.d}/node_modules/x/secrets.py"))
        self.assertNotIn("SENTINEL", tools.Bash(f"cat {self.d}/src/secrets.py"))
        tools.roots.append(tools.BASE)
        self.assertIn("Exit code 0", tools.Bash(f"{sys.executable} -c 'import secrets, ssl'"))

    @sandbox
    def test_working_folder(self):
        work, other = self.d / "work", self.d / "other"
        work.mkdir(), other.mkdir()
        (other / "a.txt").write_text("OUTSIDE")
        (work / "link.txt").symlink_to(other / "a.txt")
        tools.roots[:] = [work]
        previous = os.getcwd()
        os.chdir(work)
        self.addCleanup(os.chdir, previous)
        # Refused by the user: nothing gets through.
        self.ask.return_value = "no"
        for call in (("Read", {"path": other / "a.txt"}), ("Read", {"path": "../other/a.txt"}),
                     ("Read", {"path": "link.txt"}), ("LS", {"path": ".."}), ("Write", {"path": other / "b", "content": "x"}),
                     ("Bash", {"command": "cat ../other/a.txt"}), ("Bash", {"command": "ls ~"})):
            with self.assertRaises(tools.Rejected, msg=call):
                tools.call(*call)
        # The sandbox holds even when the path is hidden from Luna.
        self.ask.return_value = "yes"
        hidden = "d=oth; cat ../${d}er/a.txt; echo x > ../${d}er/new.txt; rm ../${d}er/a.txt; echo ok > in.txt; cat in.txt"
        out = tools.Bash(hidden)
        self.assertNotIn("OUTSIDE", out)
        self.assertIn("ok", out)
        self.assertEqual([p.name for p in other.iterdir()], ["a.txt"])
        # "Yes" is valid once, "always" for the session.
        self.assertIn("OUTSIDE", tools.Bash("cat ../other/a.txt"))
        self.assertFalse(tools.readable)
        self.ask.return_value = "always"
        self.assertIn("OUTSIDE", tools.Read(other / "a.txt"))
        self.ask.return_value = "no"
        self.assertIn("OUTSIDE", tools.Read(other / "a.txt"))
        # Reading does not give the right to write, even with automatic edits.
        tools.mode = "accept edits"
        with self.assertRaises(tools.Rejected):
            tools.Write(other / "b.txt", "x")
        tools.Write(work / "b.txt", "x")
        tools.roots.append(other)
        tools.Write(other / "b.txt", "x")

    @sandbox
    def test_auto_mode(self):
        tools.mode = "auto"
        f = self.d / "a.txt"
        tools.Write(f, "x")
        self.assertIn("hello", tools.Bash("echo hello"))
        self.ask.assert_not_called()
        self.ask.return_value = "no"
        for c in (f"rm {f}", f"sed -i '' s/x/y/ {f}", f"cp {f} b", "git push", f"echo y > {f}"):
            with self.assertRaises(tools.Rejected, msg=c):
                tools.Bash(c)
        with self.assertRaises(tools.Rejected):
            tools.Read(tools.HOME / "Documents")
        with mock.patch.object(tools, "command_network", True), self.assertRaises(tools.Rejected):
            tools.Bash("echo network")
        self.assertEqual(f.read_text(), "x")

    def test_voice_words(self):
        for text, rest in (("Luna, quelle heure est-il ?", "Quelle heure est-il ?"), ("Lunar.", ""), ("Louna, stop.", "Stop."),
                           ("Et Luna, lis le fichier", "Lis le fichier"), ("Diluna lis ça", "Lis ça"), ("Луна, стоп", "Стоп"),
                           ("La lune est belle.", None), ("Lundi, on mange", None), ("Il est où Luna ?", None),
                           ("Pas besoin, merci", None), ("", None)):
            self.assertEqual(voice.after_wake(text, "Luna"), rest, text)
        self.assertEqual(voice.after_wake("Hey Jarvis, allume", "jarvis"), "Allume")
        self.assertTrue(voice.is_order("Стоп.", voice.STOP) and voice.is_order("Arrête !", voice.STOP))
        self.assertFalse(voice.is_order("Arrête la musique", voice.STOP))
        self.assertTrue(voice.is_order("Lumineux, bonne nuit.", voice.LEAVE))
        self.assertFalse(voice.is_order("Raconte comment dire bonne nuit en anglais", voice.LEAVE))
        self.assertEqual(voice.language("Bonne nuit.", "en"), "fr")
        self.assertTrue(voice.is_order("Be quiet.", voice.STOP) and voice.is_order("Good night, Luna!", voice.LEAVE))
        self.assertIn("on the screen", voice.to_speech("```\nx\n```", "de"))
        self.assertEqual(voice.to_speech("**Total** : 12 500,50 € 😺\n| a | b |\n- Luna", "fr"), "Total : 12500 euros 50 Louna")
        self.assertEqual(voice.sentences("Bonjour. Il est 12.5 h"), ("Bonjour. ", "Il est 12.5 h"))

    def test_voice_download(self):
        """A dropped connection is retried, then reported."""
        with mock.patch.object(voice, "load_ears", side_effect=[OSError("net"), None]) as ears, \
                mock.patch("time.sleep"), mock.patch("builtins.print"), mock.patch.dict(os.environ):
            voice.setup({})
            self.assertEqual(ears.call_count, 2)
            ears.side_effect = OSError("net")
            with self.assertRaises(voice.VoiceError):
                voice.setup({})

    def test_voice_language(self):
        for text, lang in (("Quelle heure est-il ?", "fr"), ("What time is it?", "en"), ("Il est 13 h 31.", "fr"),
                           ("It's half past one.", "en"), ("Wie spät ist es?", "de"), ("¿Qué hora es?", "es"),
                           ("Raconte-moi une histoire sur la mer.", "fr"), ("Tell me a story about the sea.", "en"),
                           ("L'addition s'élève à 12 euros.", "fr"), ("Rome.", "fr"), ("180.", "fr")):
            self.assertEqual(voice.language(text, "fr"), lang, text)
        self.assertEqual(voice.language("Rome.", "en"), "en")

    def test_voice_conversation(self):
        mouth = mock.Mock(talking=False, ended=0.0, spoken="")
        talk = voice.Conversation(mock.Mock(), mouth, "luna")
        said = lambda text, t=100.0: talk.request(voice.Heard(text, t, t + 1))
        self.assertIsNone(said("Quelle heure est-il ?"))
        self.assertEqual(said("Luna, bonjour"), "Bonjour")
        talk.open_until = 105.0
        self.assertEqual(said("Et demain ?"), "Et demain ?")  # follow-up without the wake word
        self.assertIsNone(said("Et demain ?", 106.0))
        mouth.talking, mouth.spoken = True, "Je suis Luna, ton assistant."
        self.assertIsNone(said("Luna, ton assistant"))  # its own voice
        self.assertIsNone(said("Et demain ?"))  # the television, while it talks
        self.assertEqual(said("Luna, stop"), "Stop")

    def test_invented_figures(self):
        """Figures stated without a calculation are redone, and not spoken before that."""
        app = main.App()
        app.mouth = mock.Mock()
        say = lambda t: {"role": "assistant", "content": t}
        calc = {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "Data", "arguments": {"sql": "SELECT 1000.5 + 234"}}}]}
        for answers, spoken in (([calc, say("Total 9 999,00 €"), calc, say("Total 1 234,50 €")], "Total 1 234,50 €"),
                                ([calc, say("Total 9 999,00 €"), say("Total 8 888,00 €")], "Total 8 888,00 €")):
            app.agent = agent.Agent()
            app.mouth.reset_mock()
            todo = iter(answers)
            with mock.patch.object(app, "generate", lambda m: dict(next(todo))), main.console.capture() as out:
                app.turn("total ?")
            self.assertEqual(app.mouth.say.call_args_list[0], mock.call(spoken))
            self.assertIsNone(next(todo, None))
            self.assertEqual("check before use" in out.get(), "8 888" in spoken)

    @sandbox
    def test_isolation(self):
        """Commands cannot reach the clipboard or other programs, nor fill the memory."""
        self.assertIn("Exit code 0\n0", tools.Bash("pbpaste | wc -c | tr -d ' '"))
        self.assertNotIn("reached", tools.Bash(f"kill -0 {os.getpid()} && echo reached"))
        with mock.patch.object(tools, "OUTPUT_LIMIT", 1000):
            code, out = tools.run(["/bin/sh", "-c", "echo start; yes | head -c 500000; echo end"])
        self.assertTrue(out.startswith("start") and out.endswith("end\n") and len(out) < 200_000)
        with self.assertRaises(tools.Refusal):
            tools.run(["/bin/sh", "-c", "yes"], timeout=0.5)

    def test_files_run_later(self):
        tools.mode = "auto"
        tools.Write(self.d / "a.txt", "x")
        self.ask.assert_not_called()
        self.ask.return_value = "no"
        for name in (".git/hooks/pre-commit", ".zshrc"):
            with self.assertRaises(tools.Rejected):
                tools.Write(self.d / name, "x")

    def test_failures(self):
        """A crash in a tool or a stopped Ollama does not end the conversation."""
        with mock.patch.dict(tools.FUNCTIONS, {"LS": mock.Mock(side_effect=KeyError("x"))}):
            self.assertFalse(tools.call("LS", {})[1])
        self.assertFalse(tools.call("Nope", {})[1])
        self.assertFalse(tools.call("LS", {"wrong": 1})[1])
        a = agent.Agent()
        with mock.patch.object(a, "request", side_effect=ConnectionRefusedError), \
                mock.patch.object(agent, "start_server", side_effect=agent.ModelError("down")) as start:
            with self.assertRaises(agent.ModelError):
                list(a.stream(a.messages))
            start.assert_called_once()

    def test_regions(self):
        rows = [(Decimal("1234.50"), datetime.date(2026, 12, 31))]
        for region, csv_line, shown in (("eu", "1234,50;31/12/2026", "1\u00a0234,50"), ("us", "1234.50,12/31/2026", "1,234.50"),
                                        ("uk", "1234.50,31/12/2026", "1,234.50")):
            with mock.patch.object(export, "REGION", region):
                self.assertIn(csv_line, export.to_csv(["a", "b"], rows).decode("utf-8-sig"))
                self.assertEqual(export.figure(rows[0][0]), shown)
                kind, values, _, warnings = data.convert(["02/01/2026", "03/01/2026"], [1, 2], "d")
                self.assertEqual(values[0].month, 2 if region == "us" else 1)
                self.assertIn("cannot be told apart", warnings[0])
                self.assertFalse(data.convert(["02/01/2026", "31/01/2026"], [1, 2], "d")[3])
        known = ["RESULT 1\nt\n12345.00\n1234.56"]
        self.assertEqual(data.unverified("$12,345 and $1,234.56, so 12 345 €", known), [])
        self.assertEqual(data.unverified("$99,345", known), ["99,345"])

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
