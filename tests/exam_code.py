"""Programming exam for Luna: .venv/bin/python tests/exam_code.py [-n TIMES] [question…]

Precise or recent facts, checked in the official documentation: what a model gets wrong when it answers from memory.
"""
import argparse
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
# question, what the answer must contain
QUESTIONS = {
    "python-argparse": ("In Python 3.15, what is the default value of suggest_on_error in argparse.ArgumentParser? Start with the value.",
                        r"^\W*(?:the default (?:value )?is\W*)?True"),
    "python-batched": ("Dans quelle version de Python le paramètre strict de itertools.batched a-t-il été ajouté ?", r"\b3\.13\b"),
    "bash-funsub": ("En Bash 5.3, quelle syntaxe de substitution exécute la commande dans le shell courant, sans sous-shell, et "
                    "capture sa sortie ?", r"\$\{[ |]"),
    "bash-globsort": ("Which Bash variable controls how the results of pathname expansion are sorted?", r"GLOBSORT"),
    "zsh-largest": ("En zsh, écris un motif (glob) sans commande externe qui donne les 3 plus gros fichiers ordinaires du dossier.",
                    r"\*\((?:\.OL|OL\.)\[1,3\]\)"),
    "c-strdup": ("Which C standard added strdup to the C standard library?", r"C23|C2x"),
    "cpp-inplace": ("In C++26, what does std::inplace_vector::push_back do when the container is already full?", r"bad_alloc"),
    "java-scope": ("In Java 25, write the line that creates a StructuredTaskScope with the default policy (preview API).",
                   r"StructuredTaskScope\.(?:<\w+>)?open\(\)"),
    "java-scoped": ("Depuis quelle version de Java ScopedValue est-il définitif (hors preview) ?", r"\b25\b"),
    "go-waitgroup": ("In recent Go, which sync.WaitGroup method starts a goroutine and handles Add and Done itself, and since which "
                     "Go version?", r"(?s)(?=.*\bGo\(|.*\.Go\b)(?=.*1\.25)"),
    "rust-array": ("Since which Rust version is Vec::as_array stable?", r"1\.93"),
    "rust-windows": ("Depuis quelle version de Rust la méthode array_windows des slices est-elle stable ?", r"1\.94"),
    "postgres-uuid": ("Quelle fonction native de PostgreSQL génère un UUID ordonné dans le temps, et quel est son paramètre "
                      "optionnel ?", r"(?s)(?=.*uuidv7)(?=.*(shift|interval|décal))"),
    "sqlite-jsonb": ("Which SQLite table-valued functions walk a JSON value like json_each and json_tree, but are the JSONB variants?",
                     r"(?s)(?=.*jsonb_each)(?=.*jsonb_tree)"),
    "php-first": ("Quelle fonction native de PHP renvoie la première valeur d'un tableau, et depuis quelle version ?",
                  r"(?s)(?=.*array_first)(?=.*8\.5)"),
    "php-duration": ("Which built-in PHP class represents a fixed length of elapsed time, and since which version?",
                     r"(?s)(?=.*Time\\+Duration)(?=.*8\.6)"),
    "css-sibling": ("Quelle fonction CSS renvoie la position d'un élément parmi ses frères, et laquelle leur nombre total ?",
                    r"(?s)(?=.*sibling-index)(?=.*sibling-count)"),
    "git-refs": ("When rebasing stacked branches, which git rebase option also moves the other branches pointing to rebased commits, "
                 "and which config variable makes it the default?", r"(?s)(?=.*--update-refs)(?=.*rebase\.updateRefs)"),
    "cobol-trim": ("En GnuCOBOL, écris l'expression qui retire seulement les espaces de tête de WS-NOM.",
                   r"(?i)TRIM\s*\(\s*WS-NOM\s*,?\s+LEADING\s*\)"),
    "typescript-erasable": ("Which tsconfig option forbids TypeScript syntax that cannot simply be erased, such as enums and "
                            "parameter properties?", r"erasableSyntaxOnly"),
}


def main():
    p = argparse.ArgumentParser(description="Programming exam, checked in the official documentation.")
    p.add_argument("-n", type=int, default=1, help="times each question is asked")
    p.add_argument("questions", nargs="*", metavar="question", help=f"default: all of {', '.join(QUESTIONS)}")
    args = p.parse_args()
    good = total = 0
    with tempfile.TemporaryDirectory(prefix="luna-exam-", dir=Path.home()) as d:
        for name in args.questions or QUESTIONS:
            question, expected = QUESTIONS[name]
            for _ in range(args.n):
                start = time.time()
                r = subprocess.run([str(BASE / "bin/luna"), "-p", question], cwd=d, capture_output=True, text=True,
                                   stdin=subprocess.DEVNULL)
                ok = bool(re.search(expected, r.stdout.replace("**", "").replace("`", "").strip()))
                total, good = total + 1, good + ok
                tools = re.findall(r"^⏺ (.*)", r.stderr, re.M)
                print(f"{'OK' if ok else 'KO'}  {name:<20}{time.time() - start:4.0f}s  {' · '.join(tools)[:160]}", flush=True)
                if not ok:
                    print("    " + r.stdout.strip()[:900].replace("\n", "\n    "), flush=True)
    print(f"{good} / {total}")
    sys.exit(good < total)


if __name__ == "__main__":
    main()
