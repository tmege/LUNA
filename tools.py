"""Tools pab7 can use, and the rules that protect files and secrets."""
import datetime
import difflib
import os
import re
import shutil
import signal
import subprocess
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent
HOME = Path.home().resolve()
NOTES = BASE / "memory" / "notes.md"
BACKUPS = BASE / "backups"
MAX_OUTPUT = 8000  # characters returned to the model per call (it reads ~80 tokens/s)
SKIPPED_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "Library", ".Trash"}

command_network = False
mode = "default"  # default | accept edits | plan
allowed_commands = set()  # exact commands approved for the session
seen = {}  # path -> modification time when it was read


class Refusal(Exception):
    """Forbidden or impossible action; the message goes back to the model."""


class Rejected(Refusal):
    """The user said no: the turn stops."""


def ask(kind, title, body, question, always=None, risky=False):
    """Replaced by the interface. Returns 'yes', 'always' or 'no'. Without a terminal: no."""
    return "no"


def confirm(*args, **kwargs):
    answer = ask(*args, **kwargs)
    if answer == "no":
        raise Rejected("The user rejected this action. Do not retry it.")
    return answer


def clean(text):
    """Strips control characters, so nothing can disguise what is displayed."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f‪-‮⁦-⁩]", "", text)


# ---------- Secrets ----------

# Matched against the full lowercase path. Kept simple: the macOS sandbox uses them too.
SECRETS = [
    r"/\.(ssh|gnupg|aws|azure|kube|docker|password-store)(/|$)",
    r"/\.config/(gcloud|gh|op)(/|$)",
    r"/library/(keychains|cookies|passwords)(/|$)",
    r"/library/application support/(google/chrome|firefox|bravesoftware|1password|bitwarden)(/|$)",
    r"/\.env[^/]*$",
    r"/[^/]*\.(env|pem|key|p12|pfx|kdbx|keystore|jks|ppk|asc|gpg|keychain|keychain-db)$",
    r"/id_(rsa|dsa|ecdsa|ed25519)[^/]*$",
    r"/\.(netrc|npmrc|pypirc|pgpass|git-credentials|htpasswd|zsh_history|bash_history)$",
    r"/[^/]*(credential|secret|password|passwd|mot-de-passe|mot_de_passe|mots-de-passe|mots_de_passe|motdepasse|mot de passe|mots de passe)[^/]*(/|$)",
]


def is_secret(path):
    candidates = [str(path).lower()] + [str(p).lower() for p in Path(path).parents]
    return any(re.search(s, c) for s in SECRETS for c in candidates)


def resolve(path, writing=False):
    absolute = Path(os.path.abspath(os.path.expanduser(str(path))))
    real = absolute.resolve()
    if is_secret(absolute) or is_secret(real):
        raise Refusal("Access denied: this path looks like a secrets file.")
    if HOME != real and HOME not in real.parents:
        if writing:
            raise Refusal("Writing outside the home folder is not allowed.")
        confirm("read", "Read outside your home folder", str(real), "Do you want to allow this?")
    return real


def any_case(pattern):
    """Turns each letter a into [aA]: the sandbox is case-sensitive, macOS file names are not."""
    out, in_class = [], False
    for c in pattern:
        if c == "[":
            in_class = True
        elif c == "]":
            in_class = False
        out.append(f"[{c}{c.upper()}]" if c.isalpha() and not in_class else c)
    return "".join(out)


def sandbox_profile():
    lines = ["(version 1)", "(allow default)"]
    lines += [f'(deny file-read* file-write* (regex #"{any_case(s)}"))' for s in SECRETS]
    # Stops a command from leaving the sandbox through another program.
    lines.append('(deny process-exec (literal "/usr/bin/security") (literal "/usr/bin/open")'
                 ' (literal "/usr/bin/osascript") (literal "/bin/launchctl"))')
    if not command_network:
        lines.append("(deny network*)")
    return "\n".join(lines)


# ---------- Files ----------

def load_text(p):
    if not p.is_file():
        raise Refusal(f"File not found: {p}")
    if p.stat().st_size > 20_000_000:
        raise Refusal("File too large (over 20 MB).")
    data = p.read_bytes()
    if b"\0" in data[:8000]:
        raise Refusal("Binary file: cannot be read as text.")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refusal("This file is not UTF-8 text.")


def LS(path="."):
    p = resolve(path)
    if not p.is_dir():
        raise Refusal(f"Folder not found: {p}")
    entries = sorted(p.iterdir(), key=lambda e: e.name.lower())
    names = [e.name + ("/" if e.is_dir() else "") for e in entries[:200]]
    if len(entries) > 200:
        names.append(f"… and {len(entries) - 200} more")
    return f"{p}\n" + ("\n".join(names) or "(empty)")


def Read(path, offset=1, limit=150):
    p = resolve(path)
    lines = load_text(p).splitlines()
    offset, limit = max(1, int(offset)), max(1, min(int(limit), 400))
    seen[p] = p.stat().st_mtime_ns
    body = "\n".join(f"{offset + i}\t{l}" for i, l in enumerate(lines[offset - 1:offset - 1 + limit]))
    return f"{p}: {len(lines)} lines in total, shown from line {offset}\n{body}"


def walk(root):
    for folder, subs, files in os.walk(root):
        subs[:] = sorted(s for s in subs if s not in SKIPPED_DIRS and not is_secret(Path(folder) / s))
        for f in sorted(files):
            p = Path(folder) / f
            if not p.is_symlink() and not is_secret(p):
                yield p


def Search(text, path=".", target="content"):
    root = resolve(path)
    if not root.exists():
        raise Refusal(f"Path not found: {root}")
    wanted, found, end = text.lower(), [], time.time() + 20
    for p in ([root] if root.is_file() else walk(root)):
        if time.time() > end:
            found.append("… stopped after 20 s: incomplete results, use a more specific folder.")
            break
        if len(found) >= 60:
            found.append("… more than 60 results: narrow the search.")
            break
        if target == "name":
            if wanted in p.name.lower():
                found.append(str(p))
            continue
        try:
            if p.stat().st_size > 2_000_000:
                continue
            data = p.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8000]:
            continue
        for n, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
            if wanted in line.lower():
                found.append(f"{p}:{n}: {line.strip()[:200]}")
                if len(found) >= 60:
                    break
    return "\n".join(found) or "No results."


def make_diff(old, new):
    return list(difflib.unified_diff((old or "").splitlines(), new.splitlines(), lineterm=""))[2:]


def apply(p, old, new):
    """Shows the diff, asks, backs up the previous version, then writes."""
    global mode
    if mode == "plan":
        raise Refusal("Plan mode is on: do not change anything, present a plan instead.")
    if old == new:
        return "No change."
    stamp = p.stat().st_mtime_ns if old is not None else None
    if mode != "accept edits":
        verb = "Create file" if old is None else "Edit file"
        if confirm("diff", f"{verb} {p}", make_diff(old, new), f"Do you want to {verb.split()[0].lower()} {p.name}?",
                   always="Yes, allow all edits during this session") == "always":
            mode = "accept edits"
    else:
        show_diff(make_diff(old, new))
    note = ""
    if old is not None:
        if not p.exists() or p.stat().st_mtime_ns != stamp:
            raise Refusal("The file changed in the meantime: read it again.")
        dest = BACKUPS / datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f") / p.relative_to(HOME)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dest)
        note = f" Previous version saved to {dest}"
    elif p.exists():
        raise Refusal("The file was created in the meantime: read it first.")
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    seen[p] = p.stat().st_mtime_ns
    return f"Wrote {p}.{note}"


def show_diff(lines):
    """Replaced by the interface."""


def check_read(p):
    if seen.get(p) != p.stat().st_mtime_ns:
        raise Refusal("Read this file first (not read yet, or changed since).")


def Write(path, content):
    p = resolve(path, writing=True)
    if p.is_dir():
        raise Refusal("This path is a folder.")
    old = None
    if p.exists():
        check_read(p)
        old = load_text(p)
    return apply(p, old, content)


def Edit(path, old_text, new_text):
    p = resolve(path, writing=True)
    content = load_text(p)
    check_read(p)
    n = content.count(old_text) if old_text else 0
    if n != 1:
        raise Refusal(f"old_text must appear exactly once (found {n} times).")
    return apply(p, content, content.replace(old_text, new_text))


# ---------- Commands ----------

RISKY = re.compile(
    r"\b(rm|rmdir|unlink|shred|dd|mkfs|diskutil|sudo|truncate|kill|killall|pkill|shutdown|reboot|chown|chmod|"
    r"mv|rsync|crontab|defaults)\b|-delete\b|--force\b|--hard\b|\bgit\s+(clean|reset|checkout|restore|push)\b|"
    r"\bfind\b.*-exec|\|\s*(ba|z)?sh\b|(?<![0-9&>])>(?![>&])")


def run(argv, env=None, timeout=120):
    proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, env=env, start_new_session=True)
    try:
        out, _ = proc.communicate(timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt) as e:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        if isinstance(e, KeyboardInterrupt):
            raise
        raise Refusal(f"Command stopped after {timeout} seconds.")
    return proc.returncode, out.decode("utf-8", "replace")


def Bash(command):
    if mode == "plan":
        raise Refusal("Plan mode is on: do not run commands, present a plan instead.")
    if command != clean(command):
        raise Refusal("The command contains control characters: refused.")
    risky = bool(RISKY.search(command))
    key = (os.getcwd(), command)
    if risky or key not in allowed_commands:
        if confirm("command", "Bash command", command, "Do you want to run this command?", risky=risky,
                   always=None if risky else "Yes, and don't ask again for this exact command") == "always":
            allowed_commands.add(key)
    env = {k: v for k, v in os.environ.items()
           if not re.search(r"KEY|TOKEN|SECRET|PASS|CREDENTIAL|AUTH", k, re.I)}
    code, out = run(["/usr/bin/sandbox-exec", "-p", sandbox_profile(), "/bin/zsh", "-f", "-c", command], env)
    return f"Exit code {code}\n{out}"


# ---------- Notes ----------

def read_notes():
    return NOTES.read_text(encoding="utf-8") if NOTES.exists() else ""


def Remember(note):
    note = " ".join(clean(note).split())[:400]
    if not note:
        raise Refusal("Empty note.")
    NOTES.parent.mkdir(parents=True, exist_ok=True)
    with open(NOTES, "a", encoding="utf-8") as f:
        f.write(f"- {datetime.date.today()}: {note}\n")
    return "Note saved."


# ---------- Declaration ----------

def tool(function, description, required, **params):
    props = {k: v if isinstance(v, dict) else {"type": "string", "description": v} for k, v in params.items()}
    return function, {"type": "function", "function": {
        "name": function.__name__, "description": description,
        "parameters": {"type": "object", "required": required, "properties": props}}}


TOOLS = [
    tool(LS, "Lists a folder.", [], path="Folder, default: current folder"),
    tool(Read, "Reads part of a text file, with line numbers.", ["path"], path="File path",
         offset={"type": "integer", "description": "First line (default 1)"},
         limit={"type": "integer", "description": "Number of lines (default 150, max 400)"}),
    tool(Search, "Finds an exact text (case-insensitive) in file contents or file names.", ["text"],
         text="Text to find", path="Folder or file to search in",
         target={"type": "string", "enum": ["content", "name"], "description": "Default: content"}),
    tool(Write, "Creates a file or replaces all of its content.", ["path", "content"],
         path="File path", content="Full content"),
    tool(Edit, "Replaces one unique passage of a file you have read.", ["path", "old_text", "new_text"],
         path="File path", old_text="Exact passage to replace, without line numbers", new_text="New passage"),
    tool(Bash, "Runs a zsh command in the current folder. No access to secrets.", ["command"],
         command="Full command"),
    tool(Remember, "Saves one line: a lasting preference or decision the user just expressed. "
         "Not for plain questions, nor to describe the current request. Never a secret.", ["note"], note="The note"),
]
FUNCTIONS = {s["function"]["name"]: f for f, s in TOOLS}
SCHEMAS = [s for _, s in TOOLS]


def call(name, args):
    """Runs a tool. Returns (result, succeeded). Rejected goes up to the caller."""
    try:
        if name not in FUNCTIONS:
            raise Refusal(f"Unknown tool: {name}")
        result, ok = FUNCTIONS[name](**args), True
    except Rejected:
        raise
    except (Refusal, OSError, TypeError, ValueError) as e:
        result, ok = f"ERROR: {e}", False
    if len(result) > MAX_OUTPUT:
        result = result[:MAX_OUTPUT] + "\n… (truncated: ask for a more specific part)"
    return result, ok
