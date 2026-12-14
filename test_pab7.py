"""Tests sans modèle : python3 -m unittest"""
import os, shutil, socket, tempfile, unittest
from pathlib import Path
from unittest import mock
import pab7


class Tests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="pab7-test-", dir=pab7.HOME)).resolve()
        self.addCleanup(shutil.rmtree, self.d)
        for nom, val in (("SAUVEGARDES", self.d / "sauv"), ("NOTES", self.d / "mem" / "notes.md")):
            m = mock.patch.object(pab7, nom, val); m.start(); self.addCleanup(m.stop)
        self.oui = mock.patch.object(pab7, "confirmer"); self.conf = self.oui.start(); self.addCleanup(self.oui.stop)
        pab7.lus.clear()

    def test_secrets(self):
        for n in (".env", ".ENV.local", "cle.PEM", "id_rsa", "mes-passwords.txt"):
            (self.d / n).write_text("SENTINELLE")
            with self.assertRaises(pab7.Refus): pab7.lire_fichier(self.d / n)
            self.assertNotIn("SENTINELLE", pab7.executer_commande(f"cat '{self.d / n}'"), n)
        (self.d / "Secrets").mkdir(); (self.d / "Secrets" / "a.txt").write_text("SENTINELLE")
        self.assertNotIn("SENTINELLE", pab7.executer_commande(f"cat '{self.d}/Secrets/a.txt'"))
        (self.d / "lien.txt").symlink_to(self.d / ".env")
        with self.assertRaises(pab7.Refus): pab7.lire_fichier(self.d / "lien.txt")
        self.assertNotIn("SENTINELLE", pab7.executer_commande(f"cat '{self.d}/lien.txt'"))
        self.assertEqual(pab7.chercher("sentinelle", self.d), "Aucun résultat.")

    def test_ecriture(self):
        f = self.d / "a.txt"
        pab7.ecrire_fichier(f, "un\ndeux\n")
        pab7.lus.clear()
        with self.assertRaises(pab7.Refus): pab7.ecrire_fichier(f, "x")
        pab7.lire_fichier(f)
        pab7.modifier_fichier(f, "deux", "trois")
        self.assertEqual(f.read_text(), "un\ntrois\n")
        self.assertEqual([p.read_text() for p in (self.d / "sauv").rglob("a.txt")], ["un\ndeux\n"])
        with self.assertRaises(pab7.Refus): pab7.ecrire_fichier("/tmp/pab7-interdit", "x")

    def test_refus(self):
        self.conf.side_effect = pab7.Refus("non")
        f = self.d / "b.txt"
        self.assertIn("ERREUR", pab7.appeler_outil("ecrire_fichier", {"chemin": str(f), "contenu": "x"}))
        self.assertIn("ERREUR", pab7.appeler_outil("executer_commande", {"commande": f"touch {f}"}))
        self.assertFalse(f.exists())

    def test_commandes(self):
        self.assertIn("bonjour", pab7.executer_commande("echo bonjour"))
        self.assertNotIn("Code de sortie : 0", pab7.executer_commande("curl -sS -m 5 https://example.com"))
        with mock.patch.dict(os.environ, {"X_API_KEY": "SENTINELLE"}):
            self.assertNotIn("SENTINELLE", pab7.executer_commande("env"))
        for c in ("rm a", "echo x > a", "git reset --hard", "find . -delete"):
            self.assertTrue(pab7.RISQUE.search(c), c)
        self.assertFalse(pab7.RISQUE.search("ls 2>&1"))

    def test_notes(self):
        pab7.ajouter_note("aime\nle café")
        self.assertIn("aime le café", pab7.consulter_notes())

    def test_alleger(self):
        m = [{"role": "system", "content": "s"}]
        for i in range(30):
            m += [{"role": "user", "content": f"q{i}"}, {"role": "tool", "content": "x" * 12000},
                  {"role": "assistant", "content": "r"}]
        pab7.alleger(m)
        self.assertLessEqual(pab7.taille(m), pab7.CONFIG["contexte"] * 0.7 * 3)
        self.assertEqual((m[0]["role"], m[1]["role"]), ("system", "user"))

    def test_entree(self):
        a, b = socket.socketpair(); r, w = os.pipe()
        self.addCleanup(a.close); self.addCleanup(b.close); self.addCleanup(os.close, w)
        with mock.patch("sys.stdin", a.makefile()):
            self.assertFalse(pab7.entree_a_lire(True))
        with os.fdopen(r) as tube, mock.patch("sys.stdin", tube):
            self.assertTrue(pab7.entree_a_lire(True))


if __name__ == "__main__":
    unittest.main()
