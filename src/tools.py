"""Tools Luna can use, and the rules that protect files and secrets."""
import ast
import atexit
import base64
import contextlib
import datetime
import difflib
import io
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import warnings
from pathlib import Path

import actions as mac
import browser as chromium
import data
import export
import finance
import library
import monitor
import tax
import web as internet

MAC = sys.platform == "darwin"
WSL = bool(os.environ.get("WSL_DISTRO_NAME"))  # Linux inside Windows
SYSTEM = "macOS" if MAC else "Linux, inside Windows (WSL): the Windows disk is /mnt/c" if WSL else "Linux"
SHELL = "zsh" if MAC else "bash"
BASE = Path(__file__).resolve().parent.parent  # the folder of the project
HOME = Path.home().resolve()
NOTES = BASE / "memory" / "notes.md"
BACKUPS = BASE / "backups"
MAX_OUTPUT = 8000  # characters returned to the model per call (it reads ~80 tokens/s)
SKIPPED_DIRS = {"node_modules", ".git", ".venv", "venv", "__pycache__", "Library", ".Trash"}

IMAGES = {".png", ".jpg", ".jpeg", ".heic", ".webp", ".gif", ".tif", ".tiff", ".bmp"}
IMAGE_SIZE = 1280  # longest side in pixels: about 1,000 tokens and 15 s of reading
SCAN_SIZE = 1600  # scanned pages need more detail
MAX_SCANS = 3  # scanned pages per call

command_network = False
web = False  # web search, off unless the user turns it on
browser = False  # separate browser window, off unless the user turns it on
actions = False  # actions on the Mac (apps, reminders, calendar, volume, music), same
history = list  # replaced by the interface: messages of the current conversation
vision = True  # whether the current model can see images
# manual: asks for edits and commands. accept edits: asks for commands only. plan: changes nothing.
# auto: asks only for risky commands and access outside the working folder.
MODES = ["manual", "accept edits", "plan", "auto"]
mode = "manual"
allowed_commands = set()  # exact commands approved for the session
changes = []  # edits of the session, for /undo: (path, backup or None if created, date after writing)
roots = [Path.cwd().resolve()]  # folders Luna works in: the launch folder, plus /add-dir
readable = set()  # other folders and files opened for reading during the session
seen = {}  # path -> modification time when it was read


class Refusal(Exception):
    """Forbidden or impossible action; the message goes back to the model."""


class Rejected(Refusal):
    """The user said no: the turn stops."""


class Media(str):
    """A text result that comes with images (base64)."""
    images = ()


def ask(kind, title, body, question, always=None, risky=False):
    """Replaced by the interface. Returns 'yes', 'always' or 'no'. Without a terminal: no."""
    return "no"


def running(stop):
    """Replaced by the interface: shows that a command is running; stop() interrupts it."""
    return contextlib.nullcontext()


def confirm(*args, **kwargs):
    answer = ask(*args, **kwargs)
    if answer == "no":
        raise Rejected("The user rejected this action. Do not retry it.")
    return answer


def clean(text):
    """Strips control characters, so nothing can disguise what is displayed."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "", text)


# ---------- Secrets ----------

# Matched against the full lowercase path. Kept simple: the macOS sandbox uses them too.
SECRETS = [
    r"/\.(ssh|gnupg|aws|azure|kube|docker|password-store)(/|$)",
    r"/\.config/(gcloud|gh|op)(/|$)",
    r"/library/(keychains|cookies|passwords)(/|$)",
    r"/library/application support/(google/chrome|firefox|bravesoftware|1password|bitwarden)(/|$)",
    r"/\.(mozilla|thunderbird|1password)(/|$)",
    r"/\.config/(google-chrome|chromium|bravesoftware|microsoft-edge|vivaldi|1password|bitwarden|keepassxc|rclone)[^/]*(/|$)",
    r"/\.local/share/(keyrings|kwalletd|gnome-keyring)(/|$)",
    r"/snap/(firefox|chromium|bitwarden|1password)(/|$)",
    r"/appdata/(local|locallow|roaming)(/|$)",
    r"/\.env[^/]*$",
    r"/[^/]*\.(env|pem|key|p12|pfx|kdbx|keystore|jks|ppk|asc|gpg|keychain|keychain-db)$",
    r"/id_(rsa|dsa|ecdsa|ed25519)[^/]*$",
    r"/\.(netrc|npmrc|pypirc|pgpass|git-credentials|htpasswd|zsh_history|bash_history)$",
    r"/[^/]*(credential|secret|password|passwd|mot-de-passe|mot_de_passe|mots-de-passe|mots_de_passe|motdepasse|mot de passe|mots de passe)[^/]*(/|$)",
]


def is_secret(path):
    candidates = [str(path).lower()] + [str(p).lower() for p in Path(path).parents]
    return any(re.search(s, c) for s in SECRETS for c in candidates)


def plain(name):
    return " ".join(unicodedata.normalize("NFKC", name).replace("’", "'").split())


def resolve(path, writing=False):
    absolute = Path(os.path.abspath(os.path.expanduser(str(path))))
    if not writing and not absolute.exists() and absolute.parent.is_dir():
        # macOS screenshots have special spaces and accents in their names, which the model types differently.
        same = [p for p in absolute.parent.iterdir() if plain(p.name) == plain(absolute.name)]
        absolute = same[0] if len(same) == 1 else absolute
    real = absolute.resolve()
    if is_secret(absolute) or is_secret(real):
        raise Refusal("Access denied: this path looks like a secrets file.")
    if writing and mode == "plan":
        raise Refusal("Plan mode is on: do not change anything, present a plan instead.")
    if not inside(real, roots if writing else [*roots, *readable]):
        ask_access(real, writing)
    return real


def inside(path, folders):
    return any(path == f or f in path.parents for f in folders)


def ask_access(real, writing=False):
    """Outside the working folder, the user decides. Asked even when edits are accepted automatically."""
    folder = real if real.is_dir() else real.parent
    broad = folder == HOME or folder in HOME.parents  # never opened for the whole session
    verb = "Write" if writing else "Read"
    always = None if broad else f"Yes, allow {'reading and writing' if writing else 'reading'} in {folder} during this session"
    if confirm("access", f"{verb} outside the working folder", f"{real}\n\nWorking folder: {roots[0]}",
               "Do you want to allow this?", always=always, risky=writing and broad) == "always":
        roots.append(folder) if writing else readable.add(folder)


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


# Programs and settings that commands need, in the home folder. Caches are listed one by one: the others belong to the user's applications.
WRITTEN = ["pip", "go-build", "yarn", "Yarn", "pnpm", "node", "node-gyp", "typescript", "pytest", "deno", "org.swift.swiftpm", "clang"]
# Read only: programs and packages that are later run outside the isolation, by Luna herself for some of them.
ONLY_READ = ["uv", "ms-playwright", "puppeteer", "Cypress", "electron", "pre-commit"]
PLACES = [".cache", "Library/Caches"] if MAC else [".cache"]
CACHES = [".npm", ".cargo/registry", *(f"{p}/{n}" for p in PLACES for n in WRITTEN)]
TOOLCHAINS = [".cargo", ".rustup", ".nvm", ".npm", ".pyenv", ".rbenv", ".bun", ".deno", ".volta", ".asdf", ".gitconfig", ".config/git", "go",
              *(f"{p}/{n}" for p in PLACES for n in [*WRITTEN, *ONLY_READ]),
              # On Linux, .local/share also holds the data of the user's applications.
              *([".local", "Library/pnpm"] if MAC else [".local/bin", ".local/lib", ".local/share/uv", ".local/share/pnpm", ".local/share/mise"])]
# Git runs what these files say at the next commit or status, outside the isolation.
GIT_RUNS = r"/\.git/((modules|worktrees)/.*/)?(hooks(/.*)?|config|config\.worktree)$|/\.git$"


def sandbox_profile(read=(), write=()):
    """Commands only see the working folder (plus programs), and can only write there. The last rule wins."""
    def paths(items):
        return " ".join('(subpath "' + str(p).replace("\\", "\\\\").replace('"', '\\"') + '")' for p in items)
    write = [*roots, *write]
    repo = [d / ".git" for r in write for d in r.parents if (d / ".git").exists() and d != HOME]
    lines = ["(version 1)", "(allow default)",
             "(deny file-write*)",
             f'(deny file-read-data {paths([HOME, "/Volumes", "/Users"])})',
             f"(allow file-read-data {paths([HOME / t for t in TOOLCHAINS] + repo)})",
             f'(allow file-write* {paths([HOME / c for c in CACHES] + ["/private/tmp", "/private/var/folders", "/dev"])})',
             f"(allow file-read-data {paths([*write, *readable, *read])})",
             f"(allow file-write* {paths(write)})",
             *(f'(deny file-write* (regex #"{any_case(r)}"))' for r in GIT_RUNS.split("|/"))]
    lines += [f'(deny file-read* file-read-data file-write* (regex #"{any_case(s)}"))' for s in SECRETS]
    # Installed packages have harmless files with such names: Python's secrets.py, certificates…
    installed = paths([*write, *(HOME / t for t in TOOLCHAINS), "/opt/homebrew", "/usr", "/Library", "/Applications"])
    lines.append(f'(allow file-read* file-read-data (require-all (require-any {installed}) '
                 '(regex #"/(lib/python[0-9.]+|site-packages|node_modules)/")))')
    # Stops a command from leaving the sandbox through another program.
    lines.append('(deny process-exec (literal "/usr/bin/security") (literal "/usr/bin/open")'
                 ' (literal "/usr/bin/osascript") (literal "/bin/launchctl"))')
    # Nor reach the clipboard (often a password), the keychain or the user's other programs.
    lines.append('(deny appleevent-send) (deny lsopen)')
    lines.append('(deny mach-lookup (global-name "com.apple.pasteboard.1") (global-name "com.apple.SecurityServer")'
                 ' (global-name "com.apple.securityd.xpc"))')
    # Nor see the screen, hear the microphone or use the camera, which the terminal may be allowed to do.
    lines.append('(deny process-exec (literal "/usr/sbin/screencapture")) (deny device-microphone) (deny device-camera)')
    lines.append('(deny mach-lookup (global-name "com.apple.windowserver.active") (global-name "com.apple.windowserver")'
                 ' (global-name "com.apple.replayd") (global-name "com.apple.replaykit.sharingsession")'
                 ' (global-name "com.apple.screencapture.interactive") (global-name "com.apple.audio.audiohald")'
                 ' (global-name "com.apple.audio.coreaudiod") (global-name "com.apple.cmio.registerassistantservice"))')
    lines.append('(deny signal) (allow signal (target same-sandbox))')
    if not command_network:
        lines.append("(deny network*)")
    return "\n".join(lines)


MANY = 300_000  # files looked at, to find the secrets of the folders opened to a command


def secrets_in(folder, deep=True):
    """Secrets of a folder: bubblewrap hides paths, it knows no patterns. Packages are skipped, like on macOS."""
    found, seen_files = [], 0
    for base, dirs, files in os.walk(folder):
        seen_files += len(files) + len(dirs)
        if seen_files > MANY:
            raise Refusal(f"{folder} holds too many files to protect its secrets. Open Luna in a more specific folder.")
        hidden = [d for d in dirs if is_secret(os.path.join(base, d))]
        found += [os.path.join(base, n) for n in [*hidden, *(f for f in files if is_secret(os.path.join(base, f)))]]
        dirs[:] = [] if not deep and base != str(folder) else [d for d in dirs if d not in hidden and d not in ("node_modules", "site-packages", ".git")
                                                              and not os.path.islink(os.path.join(base, d))]
    return found


def repositories(folder):
    """The .git folders inside a folder."""
    for base, dirs, _ in os.walk(folder):
        if ".git" in dirs and not os.path.islink(os.path.join(base, ".git")):
            yield Path(base).resolve() / ".git"
        dirs[:] = [d for d in dirs if d not in SKIPPED_DIRS]


def bubblewrap(read=(), write=()):
    """Linux: same rules as sandbox_profile(). The command gets its own view of the disk, without network or other programs."""
    write = [Path(p) for p in (*roots, *write)]
    repo = [d / ".git" for r in write for d in r.parents if (d / ".git").exists() and d != HOME]
    private = TEMPORARY / "tmp"
    private.mkdir(exist_ok=True)
    out = ["bwrap", "--die-with-parent", "--new-session", "--unshare-user-try", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--cap-drop", "ALL",
           *([] if command_network else ["--unshare-net"]), "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    # Personal folders, other disks, and the doors to other programs: session bus, keyring, Docker, Windows.
    for p in dict.fromkeys(map(os.path.realpath, ["/home", "/root", "/mnt", "/media", "/run", "/var/run", HOME])):
        if os.path.isdir(p):
            out += ["--tmpfs", p]
    out += ["--bind", str(private), "/tmp"]
    if command_network and os.path.exists("/run/systemd/resolve"):
        out += ["--ro-bind", "/run/systemd/resolve", "/run/systemd/resolve"]  # names of the internet
    tools_folders = [HOME / t for t in TOOLCHAINS if (HOME / t).exists()]
    opened = [(p, "--ro-bind") for p in [*tools_folders, *repo, *readable, *read]]
    opened += [(HOME / c, "--bind") for c in CACHES if (HOME / c).is_dir()] + [(p, "--bind") for p in write]
    # The folders that contain others first, otherwise they would cover them again.
    for p, how in sorted(opened, key=lambda o: (len(Path(o[0]).resolve().parts), o[1] == "--bind")):
        out += [how, str(Path(p).resolve()), str(p)]
    for p in dict.fromkeys(str(Path(p)) for p, _ in opened):
        if os.path.isdir(p):
            for s in secrets_in(p, deep=Path(p) not in tools_folders):
                if os.path.isdir(s) and not os.path.islink(s):
                    out += ["--tmpfs", s]
                elif os.path.isfile(s) and not os.path.islink(s):
                    out += ["--ro-bind", "/dev/null", s]
    for p in write:
        for git in repositories(p):
            for name in ("hooks", "config"):
                if name == "hooks" or (git / name).exists():
                    (git / name).mkdir(exist_ok=True) if name == "hooks" else None
                    out += ["--ro-bind", str(git / name), str(git / name)]
    for p in dict.fromkeys(map(os.path.realpath, ["/home", "/root", "/mnt", "/media", HOME])):  # a file written there would silently vanish
        if os.path.isdir(p) and Path(p) not in [w.resolve() for w in write]:
            out += ["--remount-ro", p]
    return out


TEMPORARY = None  # temporary folder of the commands, kept for the session


def sandbox(command, read=(), write=(), folder=None):
    """The full command line, isolated. Without isolation, nothing is run."""
    global TEMPORARY
    if MAC:
        return ["/usr/bin/sandbox-exec", "-p", sandbox_profile(read, write), "/bin/zsh", "-f", "-c", command]
    if not shutil.which("bwrap"):
        raise Refusal("Commands are disabled: the isolation tool is missing. The user must install the bubblewrap package, or run install.sh again.")
    if TEMPORARY is None:
        TEMPORARY = Path(tempfile.mkdtemp(prefix="luna-"))
        atexit.register(shutil.rmtree, TEMPORARY, ignore_errors=True)
    return [*bubblewrap(read, write), "--chdir", str(folder or os.getcwd()), "/bin/bash", "--norc", "--noprofile", "-c", command]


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


def shrink(p, size):
    """Reduces an image and returns it in base64, with the macOS 'sips' tool (it also reads iPhone photos) or Pillow."""
    if p.stat().st_size > 100_000_000:
        raise Refusal("Image too large (over 100 MB).")
    if not MAC:
        from PIL import Image, ImageOps
        if p.suffix.lower() == ".heic":
            raise Refusal("iPhone photos (HEIC) can only be read on a Mac: convert it to JPEG first.")
        try:
            with Image.open(p) as source:
                image, sides = ImageOps.exif_transpose(source), list(source.size)
                image.thumbnail((size, size))
                kind = "PNG" if p.suffix.lower() in (".png", ".gif") else "JPEG"
                out = io.BytesIO()
                image.convert("RGBA" if kind == "PNG" else "RGB").save(out, kind)
        except (OSError, ValueError, Image.DecompressionBombError):
            raise Refusal("This image cannot be read (damaged or unknown format).") from None
        return base64.b64encode(out.getvalue()).decode(), sides
    code, out = run(["/usr/bin/sips", "-g", "pixelWidth", "-g", "pixelHeight", str(p)], timeout=30)
    sides = [int(n) for n in re.findall(r"pixel(?:Width|Height): (\d+)", out)]
    if code or len(sides) != 2:
        raise Refusal("This image cannot be read (damaged or unknown format).")
    kind = "png" if p.suffix.lower() in (".png", ".gif") else "jpeg"
    with tempfile.TemporaryDirectory() as d:
        dest = Path(d) / f"image.{kind}"
        resize = ["-Z", str(size)] if max(sides) > size else []
        code, _ = run(["/usr/bin/sips", "-s", "format", kind, *resize, str(p), "--out", str(dest)], timeout=60)
        if code or not dest.is_file():
            raise Refusal("This image could not be converted.")
        return base64.b64encode(dest.read_bytes()).decode(), sides


def read_image(p):
    if not vision:
        raise Refusal("The current model cannot see images.")
    data, (w, h) = shrink(p, IMAGE_SIZE)
    result = Media(f"{p}: image {w}x{h}, attached.")
    result.images = (data,)
    return result


def read_pdf(p, pages=""):
    import pypdfium2 as pdfium  # loaded only when needed
    if p.stat().st_size > 200_000_000:
        raise Refusal("PDF too large (over 200 MB).")
    try:
        doc = pdfium.PdfDocument(p)
    except pdfium.PdfiumError:
        raise Refusal("This PDF cannot be opened (damaged or protected by a password).")
    try:
        total = len(doc)
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", str(pages or f"1-{total}"))
        if not m or not 1 <= int(m[1]) <= total:
            raise Refusal(f"Invalid pages: this PDF has {total} pages. Use for example '2' or '3-5'.")
        first, last = int(m[1]), min(int(m[2] or m[1]), total)
        parts, images, size, nxt = [], [], 0, None
        for n in range(first, last + 1):
            page = doc[n - 1]
            text = clean(page.get_textpage().get_text_bounded().replace("\r\n", "\n")).strip()
            if len(text) < 20 and vision:  # scanned page: show it to the model
                if len(images) == MAX_SCANS:
                    nxt = n
                    break
                with tempfile.TemporaryDirectory() as d:
                    tmp = Path(d) / "page.png"
                    w, h = page.get_size()
                    page.render(scale=min(SCAN_SIZE / max(w, h), 10)).to_pil().save(tmp)
                    images.append(shrink(tmp, SCAN_SIZE)[0])
                text = f"(scanned page: see attached image {len(images)})"
            elif not text:
                text = "(no text on this page)"
            if parts and size + len(text) > MAX_OUTPUT - 500:
                nxt = n
                break
            parts.append(f"--- Page {n} ---\n{text}")
            size += len(text)
    finally:
        doc.close()
    more = f"\n… (stopped here: continue with pages='{nxt}-{last}')" if nxt else ""
    result = Media(f"{p}: PDF, {total} pages\n" + "\n".join(parts) + more)
    result.images = tuple(images)
    return result


def Read(path, offset=1, limit=150, pages=""):
    p = resolve(path)
    if p.is_file() and p.suffix.lower() in IMAGES:
        return read_image(p)
    if p.is_file() and p.suffix.lower() == ".pdf":
        return read_pdf(p, pages)
    if p.suffix.lower() in data.EXCEL:
        raise Refusal("This is a spreadsheet: use the Data tool.")
    lines = load_text(p).splitlines()
    offset, limit = max(1, int(offset)), max(1, min(int(limit), 400))
    seen[p] = p.stat().st_mtime_ns
    body = "\n".join(f"{offset + i}\t{l}" for i, l in enumerate(lines[offset - 1:offset - 1 + limit]))
    return f"{p}: {len(lines)} lines in total, shown from line {offset}\n{body}"


def Data(paths=(), sql="", sheet="", save_to=""):
    files = [resolve(p) for p in ([paths] if isinstance(paths, (str, Path)) else paths)]
    for p in files:
        if not p.is_file():
            raise Refusal(f"File not found: {p}")
        if not data.is_table(p):
            raise Refusal(f"{p.name}: only tables are supported (CSV, TSV, Excel, FEC).")
    if not files and not sql.strip():
        raise Refusal("Give at least one file, or a calculation in sql.")
    if save_to:
        target = resolve(save_to, writing=True)
        if not sql.strip():
            raise Refusal("save_to needs a query in sql.")
        if target.suffix.lower() not in (".csv", ".xlsx"):
            raise Refusal("save_to must end with .csv or .xlsx")
        if target in files:
            raise Refusal("Choose another name: the source file must not be replaced.")
    try:
        result = data.query(files, sql, sheet)
    except data.DataError as e:
        raise Refusal(str(e))
    if files and not sql.strip():
        result += "\nNOTE to apply rates, taxes, charges or a conversion to each line, use Tax with path: its totals match the printed lines to the cent."
    asked = next((m.get("content", "") for m in reversed(history()) if m.get("role") == "user"), "")
    if not files and re.search(r"amorti|depreciat|dégressi|degressi", asked, re.I):
        result += "\nNOTE the rules of depreciation (first year in proportion, switch to linear, last year) are in Accounting, operation depreciation, method linear or declining: use it instead of this calculation."
    if not files and re.search(r"retard|pénalité|recouvrement|overdue|late (?:fee|pay)|paid late", asked, re.I):
        result += "\nNOTE for a late payment, call Accounting, operation late_fee (amount, days, end = payment date), WITHOUT rate if the user gave none: it knows the official French rate between businesses, or says that it must be asked."
    if save_to:
        names, rows = data.results[data.last]
        content = export.to_csv(names, rows) if target.suffix.lower() == ".csv" else export.to_xlsx([("Result", names, rows)])
        note = save_file(target, content, result.split("\n", 1)[1])
        result += f"\nSAVED {len(rows)} rows to {target}.{note}"
    return result


def Accounting(operation, paths=(), save_to="", language="en", **values):
    files = [resolve(p) for p in ([paths] if isinstance(paths, (str, Path)) else paths or [])]
    for p in files:
        if not data.is_table(p):
            raise Refusal(f"{p.name}: not found, or not a table (CSV, TSV, Excel, FEC).")
    target = resolve(save_to, writing=True) if save_to else None
    if target and (target.suffix.lower() != ".xlsx" or target in files):
        raise Refusal("save_to must be a new .xlsx file.")
    if operation == "late_fee" and values.get("rate") not in (None, ""):
        heard = [m.get("content", "") for m in history() if m.get("role") in ("user", "tool")]
        try:
            made_up = heard and foreign_numbers(f"rate = {float(values['rate']):.2f}", heard)
        except (TypeError, ValueError):
            made_up = False
        if made_up:
            raise Refusal(f"The rate {values['rate']} was given neither by the user nor by a file. Call late_fee again WITHOUT rate, with end = the payment date: "
                          "the official rate of that half-year is used, or you are told to ask for it.")
    finance.lang = "fr" if str(language).lower().startswith("fr") else "en"
    try:
        tables, notes = finance.run(operation, files, **values)
    except data.DataError as e:
        raise Refusal(str(e))
    result = "\n\n".join(data.store(names, rows, 12 if len(rows) > 70 else 70, title) for title, names, rows in tables)
    result += "".join(f"\n{n if n.startswith('WARNING') else 'NOTE ' + n}" for n in notes)
    if target:
        if operation == "audit" and finance.details:
            tables = [tables[0], (tables[1][0], tables[1][1], finance.details)]
        note = save_file(target, export.to_xlsx(tables), result)
        result += f"\nSAVED {len(tables)} sheet(s) to {target}.{note}"
    return result


REGIMES = BASE / "memory" / "regimes"  # tax rules saved by the user


def foreign_numbers(rules, known):
    """Rates and limits of the rules that come neither from the user, nor from a file or a page: the model made them up."""
    def readings(text):
        found = set()
        for m in re.findall(r"\d(?:[\d\s.,'_\u00a0\u202f]*\d)?", text):
            for piece in {m, *re.split(r"\s+|, ", m)}:
                found.add(re.sub(r"\D", "", piece).strip("0"))  # 12 570, 12,570 and 12.570 are the same; 0.2 and 20 too
        return found
    seen = set().union(*map(readings, known)) if known else set()
    numbers = re.findall(r"(?<![\w.])\d[\d_]*(?:\.\d+)?(?:\s*%)?", "\n".join(line.partition("#")[0] for line in rules.split("\n")))
    return [n for n in dict.fromkeys(numbers) if n.strip() not in ("0", "1", "2", "12", "100", "0%", "100%") and re.sub(r"\D", "", n).strip("0") not in seen]


def Tax(rules="", values=None, currency="", regime="", save_as="", path="", sheet="", save_to=""):
    if not isinstance(rules, str):
        rules = "\n".join(map(str, rules or []))
    notes, heard = [], [m.get("content", "") for m in history() if m.get("role") == "user" or (m.get("role") == "tool" and m.get("tool_name") != "Tax")]
    made_up = foreign_numbers(rules, heard)
    file = resolve(path) if path else None
    if file and not data.is_table(file):
        raise Refusal(f"{file.name}: not found, or not a table (CSV, TSV, Excel).")
    target = resolve(save_to, writing=True) if save_to else None
    if target and (target.suffix.lower() != ".xlsx" or target == file):
        raise Refusal("save_to must be a new .xlsx file.")
    try:
        if regime:
            text, code, title = tax.load(REGIMES, regime)
            rules, currency = text + "\n" + rules, currency or code
            notes.append(f"regime used: {title}. Tell the user if its year does not match.")
        elif not rules.strip():
            raise Refusal(f"Give rules, or a saved regime. Saved: {', '.join(tax.saved(REGIMES)) or 'none'}.")
        saving = ""
        if save_as:
            tax.parse(rules)
            exists = (REGIMES / f"{tax.slug(save_as)}.txt").exists()
            if mode == "plan":
                raise Refusal("Plan mode is on: do not save anything.")
            confirm("text", f"{'Replace' if exists else 'Save'} the tax regime {save_as}", rules, "Are these rules right? They will be used for later calculations.")
            saving = f"\nSAVED regime {save_as}: {tax.save(REGIMES, save_as, rules, currency)}"
            if not values and not file:
                return saving.strip()
        tables, more = tax.run(rules, values, currency, file, sheet)
    except data.DataError as e:
        raise Refusal(str(e))
    result = "\n\n".join(data.store(names, rows, 70, title) for title, names, rows in tables)
    if made_up:
        result += (f"\nWARNING not given by the user nor read in a source: {', '.join(made_up[:12])}. Tell the user clearly that these values come from "
                   "your memory, may be out of date, and must be checked with the tax administration.")
    result += "".join(f"\n{n if n.startswith('WARNING') else 'NOTE ' + n}" for n in [*notes, *more])
    result += "\nNOTE computed with the rules above only: check that they say what the user asked (limits, order, base), otherwise call Tax again. Add no remark from memory about the law, the official rates or other taxes."
    if target:
        result += f"\nSAVED to {target}.{save_file(target, export.to_xlsx(tables), result)}"
    return result + saving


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


def backup(p):
    dest = BACKUPS / datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f") / (
        p.relative_to(HOME) if HOME in p.parents else str(p).lstrip("/"))
    BACKUPS.mkdir(parents=True, exist_ok=True, mode=0o700)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(p, dest)
    return dest


def undo():
    """Cancels the last edit of the session. The cancelled version is kept in backups too."""
    if not changes:
        raise Refusal("Nothing to undo in this session.")
    p, previous, stamp = changes[-1]
    if not p.exists() or p.stat().st_mtime_ns != stamp:
        raise Refusal(f"{p} was changed or removed since Luna's edit: not touching it."
                      + (f" Previous version: {previous}" if previous else ""))
    backup(p)
    if previous is None:
        p.unlink()
    else:
        shutil.copyfile(previous, p)
    changes.pop()
    seen.pop(p, None)
    # An earlier edit of the same file can now be undone in turn.
    for i in range(len(changes) - 1, -1, -1):
        if changes[i][0] == p and p.exists():
            changes[i] = (p, changes[i][1], p.stat().st_mtime_ns)
            break
    return p, previous is None


def syntax_error(p, text):
    """Immediate check, without running anything."""
    try:
        if p.suffix == ".py":
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                ast.parse(text)
        elif p.suffix == ".json" and not p.name.startswith(("tsconfig", "jsconfig")) and ".vscode" not in p.parts:
            json.loads(text)
        elif p.suffix in (".sh", ".bash"):
            code, out = run(["/bin/bash", "-n", str(p)], timeout=10)
            return out.strip()[:500] if code else None
    except (SyntaxError, ValueError) as e:
        return str(e)
    return None


def suspicious(text):
    """Replaced by the interface: amounts of a text that come from no calculation or file."""
    return []


def save_file(p, content, preview):
    """Same rules as apply(), for files that are not text: preview, permission, backup, undo."""
    global mode
    if mode == "plan":
        raise Refusal("Plan mode is on: do not change anything, present a plan instead.")
    exists = p.exists()
    if exists and not p.is_file():
        raise Refusal("This path is a folder.")
    stamp = p.stat().st_mtime_ns if exists else None
    if trusted() not in ("accept edits", "auto"):
        title = f"Replace file {p}" if exists else f"Create file {p}"
        if confirm("text", title, preview, f"Do you want to {'REPLACE' if exists else 'create'} {p.name}?",
                   always="Yes, allow all edits during this session") == "always":
            mode = "accept edits"
    if (p.stat().st_mtime_ns if p.exists() else None) != stamp:
        raise Refusal("The file changed in the meantime.")
    dest = backup(p) if exists else None
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(content)
    changes.append((p, dest, p.stat().st_mtime_ns))
    return f" Previous version saved to {dest}" if dest else ""


def PDF(path, markdown):
    p = resolve(path, writing=True)
    if p.suffix.lower() != ".pdf":
        raise Refusal("The path must end with .pdf")

    def table(m):
        n = int(m[1])
        if n not in data.results:
            raise Refusal(f"Result {n} is not available. Run the calculation again with Data, then use its number.")
        if len(data.results[n][1]) > 2000:
            raise Refusal(f"Result {n} is too long for a PDF: aggregate it, or save it as xlsx.")
        return "\n\n" + export.markdown_table(*data.results[n]) + "\n\n"
    markdown = clean(markdown)
    doubtful = suspicious(markdown)
    full = re.sub(r"\{\{\s*result\s*(\d+)\s*\}\}", table, markdown)
    try:
        content, pages = export.to_pdf(full)
    except Exception as e:  # layout errors of the library are of many kinds
        raise Refusal(f"The PDF could not be laid out: {str(e)[:300]}")
    warning = f"WARNING amounts found in no calculation or file: {' · '.join(doubtful[:8])}\n\n" if doubtful else ""
    note = save_file(p, content, warning + full)
    return f"Created {p} ({pages} page{'s' if pages > 1 else ''}).{note}" + (f"\n{warning.strip()}" if warning else "")


def runs_later(p):
    """Files that other programs execute by themselves, outside the sandbox: always ask."""
    return ".git" in p.parts or p.name in (".zshrc", ".zshenv", ".zprofile", ".zlogin", ".bashrc", ".bash_profile", ".profile") \
        or "LaunchAgents" in p.parts or (".config" in p.parts and {"autostart", "systemd"} & set(p.parts))


def apply(p, old, new):
    """Shows the diff, asks, backs up the previous version, then writes."""
    global mode
    if mode == "plan":
        raise Refusal("Plan mode is on: do not change anything, present a plan instead.")
    if old == new:
        return "No change."
    stamp = p.stat().st_mtime_ns if old is not None else None
    if trusted() not in ("accept edits", "auto") or runs_later(p):
        verb = "Create file" if old is None else "Edit file"
        if confirm("diff", f"{verb} {p}", make_diff(old, new), f"Do you want to {verb.split()[0].lower()} {p.name}?",
                   always=None if runs_later(p) else "Yes, allow all edits during this session") == "always":
            mode = "accept edits"
    else:
        show_diff(make_diff(old, new))
    note, dest = "", None
    if old is not None:
        if not p.exists() or p.stat().st_mtime_ns != stamp:
            raise Refusal("The file changed in the meantime: read it again.")
        dest = backup(p)
        note = f" Previous version saved to {dest}"
    elif p.exists():
        raise Refusal("The file was created in the meantime: read it first.")
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    seen[p] = p.stat().st_mtime_ns
    changes.append((p, dest, seen[p]))
    if error := syntax_error(p, new):
        note += f"\nSYNTAX ERROR in this file, fix it: {error}"
    return f"Wrote {p}.{note}"


def show_command(command):
    """Replaced by the interface: command run without asking."""


def show_diff(lines):
    """Replaced by the interface."""


# ---------- Web ----------

OWN = ("Web", "Browser", "Docs", "Remember", "Health")  # tools that read nothing from the computer
DONE = "Done. "  # start of the result of an action that read nothing


HELD_FILES = "[Older messages were removed. They contained files or results from this computer.]"
HELD_PAGES = "[Older messages were removed. They contained web pages.]"


def private(messages):
    """The conversation contains files, folders or command outputs."""
    return any((m.get("role") == "tool" and m.get("tool_name") not in OWN
                and not (m.get("tool_name") == "Actions" and m.get("content", "").startswith((DONE, "ERROR")))) or (m.get("role") == "user" and re.match(
        r"I ran: |Summary of our conversation", m.get("content", ""))) or "[Content already attached" in m.get("content", "")
        or HELD_FILES in m.get("content", "") for m in messages)


def browsed(messages):
    return any(m.get("tool_name") in ("Web", "Browser") or HELD_PAGES in m.get("content", "") for m in messages)


def shortened(messages, before, first):
    """After old messages were removed, keeps the memory of what they held: the protections above depend on it.
    before: (private, browsed) before the removal. first: position of the first message that remains."""
    for held, now, note in zip(before, (private(messages), browsed(messages)), (HELD_FILES, HELD_PAGES)):
        if held and not now:
            messages[first]["content"] += f"\n\n{note}"


def trusted():
    """The mode, except after a web page: then edits and commands are asked again, whatever the mode."""
    return "manual" if mode in ("accept edits", "auto") and browsed(history()) else mode


def Web(search="", url="", offset=0):
    if not web:
        raise Refusal("Web search is off. The user can turn it on with /web on.")
    if private(history()):
        raise Refusal("The web is closed in this conversation: it contains files or command outputs, and nothing of them may "
                      "leave the computer. Tell the user to start a new conversation with /clear for web searches.")
    try:
        return internet.page(url, offset) if url else internet.search(search)
    except internet.WebError as e:
        raise Refusal(str(e))


approved_sites = set()  # sites where the user allowed typing and ordinary clicks, until the window is closed


def Browser(action, url="", element=0, text="", enter=False, offset=0):
    if not browser:
        raise Refusal("The browser is off. The user can turn it on with /browser on.")
    if private(history()):
        raise Refusal("The browser is closed in this conversation: it contains files or command outputs, and nothing of them may "
                      "leave the computer. Tell the user to start a new conversation with /clear to use it.")
    if not chromium.installed():
        raise Refusal("The browser is not installed. The user can install it with: luna --setup-browser")
    w, stopped = chromium.window(), threading.Event()

    def do(function, *args):
        with running(stopped.set):
            return w.do(function, *args, stopped=stopped)

    try:
        if action == "open":
            return do(w.open, url)
        if action == "back":
            return do(w.back)
        if action == "read":
            return do(w.read, offset)
        if action == "close":
            do(w.stop)
            approved_sites.clear()
            return "The window is closed."
        if action == "look":
            if not vision:
                raise Refusal("The current model cannot see images.")
            with tempfile.TemporaryDirectory() as d:
                p = Path(d) / "page.png"
                p.write_bytes(do(w.look))
                result = Media(internet.HEADER + "What the window shows, attached. To act, use the numbers given by read.")
                result.images = (shrink(p, IMAGE_SIZE)[0],)
            return result
        if action not in ("click", "type"):
            raise Refusal("Unknown action. Possible: open, read, click, type, look, back, close.")
        facts = do(w.details, element)
        text = clean(str(text))
        enter = enter is True or str(enter).lower() == "true"
        if action == "type":
            if reason := chromium.forbidden(facts, text):
                raise Refusal(reason)
        elif facts["type"] == "file":
            raise Refusal("Luna does not send files to a site. The user can do it in the window.")
        allow_browser(action, facts, text, enter)
        return do(w.click, element, facts) if action == "click" else do(w.type, element, text, enter, facts)
    except (chromium.BrowserError, internet.WebError) as e:
        raise Refusal(str(e))


def allow_browser(action, facts, text, enter):
    """Asks before typing or pressing a button. Following a link is free, like reading a page."""
    if mode == "plan":
        raise Refusal("Plan mode is on: do not click or type, present a plan instead.")
    acts = action == "click" or enter
    serious = acts and chromium.serious(facts, enter)
    if action == "click" and re.match(r"https?://", facts["href"]) and not serious and not facts["login"]:
        return
    # A place where the user may have signed in: every action is shown.
    careful = serious or facts["login"]
    if facts["host"] in approved_sites and not careful:
        return
    name = facts["label"] or facts["type"] or facts["tag"].lower()
    lines = [f"Site: {facts['host']}", f"Click: {name}" if action == "click" else "Type: " + text.replace("\n", " ⏎ ") + f"\nIn: {name}" + ("\nThen press Enter" if enter else "")]
    if facts["filled"] and (facts["submits"] or enter):
        lines.append("Form:\n" + "\n".join(f"  {clean(l)}" for l in facts["filled"]))
    if confirm("text", "Browser", "\n".join(lines), "Do you want Luna to do this?",
               always=None if careful else f"Yes, and don't ask again on {facts['host']}, except to send, order or delete",
               risky="this may order, send, publish or delete something. Luna cannot undo it." if serious else False) == "always":
        approved_sites.add(facts["host"])


allowed_actions = set()  # light actions allowed for the session


def Actions(action, title="", when="", minutes=60, value="", notes="", place="", into=""):
    if not actions:
        raise Refusal("Actions on the Mac are off. The user can turn them on with /actions on.")
    try:
        lines, act = mac.prepare(action, *(clean(x) if isinstance(x, str) else x for x in (title, when, minutes, value, notes, place, into)))
        if lines:
            if mode == "plan" and action != "list_reminders":
                raise Refusal("Plan mode is on: do nothing, present a plan instead.")
            light = mac.LIGHT.get(action)
            if not (light and (action in allowed_actions or trusted() == "auto")):
                if confirm("text", "Action on this Mac", "\n".join(lines), "Do you want Luna to do this?",
                           always=f"Yes, and don't ask again for {light} in this session" if light else None) == "always":
                    allowed_actions.add(action)
        result = act()
    except mac.ActionError as e:
        raise Refusal(str(e))
    # What was read from an app is personal: it closes the web for this conversation (see private).
    return result if action == "list_reminders" or (action == "music" and value == "playing") else DONE + result


def Health(days=1):
    if not monitor.current:
        raise Refusal("The computer is only measured in an open conversation, unless the user turned it off in config.local.json.")
    return monitor.current.report(days)


def Docs(query="", language="", page="", offset=0):
    try:
        return library.read(page, offset) if page else library.search(query, language)
    except library.LibraryError as e:
        raise Refusal(str(e))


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
    r"mv|cp|ln|tee|patch|rsync|crontab|defaults)\b|\b(sed|perl|ruby)\b[^|;&]*\s-\w*i|-delete\b|--force\b|--hard\b|\bgit\s+(clean|reset|checkout|restore|push|switch|stash|rebase)\b|\bgit\s+branch\s+-D|"
    r"\bfind\b.*-exec|\|\s*(ba|z)?sh\b|(?<![0-9&>])>(?![>&])")


OUTPUT_LIMIT = 1_000_000  # bytes kept at the start and at the end of an output: 'yes' must not fill the memory


def run(argv, env=None, timeout=120, cwd=None, visible=False):
    stopped, late = [], []

    def stop():
        stopped.append(True)
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, env=env, start_new_session=True, cwd=cwd)
    timer = threading.Timer(timeout, lambda: (late.append(True), stop()))
    timer.start()
    start, end, skipped = b"", b"", False
    try:
        with running(stop) if visible else contextlib.nullcontext(), proc.stdout:
            while piece := proc.stdout.read1(65536):
                if len(start) < OUTPUT_LIMIT:
                    start += piece
                else:
                    skipped = skipped or len(end) + len(piece) > OUTPUT_LIMIT
                    end = (end + piece)[-OUTPUT_LIMIT:]
            proc.wait()
    except KeyboardInterrupt:
        stop()
        proc.wait()
        raise
    finally:
        timer.cancel()
    if late:
        raise Refusal(f"Command stopped after {timeout} seconds.")
    if stopped:
        raise KeyboardInterrupt
    return proc.returncode, (start + (b"\n[...]\n" if skipped else b"") + end).decode("utf-8", "replace")


def Bash(command):
    if mode == "plan":
        raise Refusal("Plan mode is on: do not run commands, present a plan instead.")
    if command != clean(command):
        raise Refusal("The command contains control characters: refused.")
    outside = outside_paths(command)
    for p in outside:
        if not inside(p, [*roots, *readable]):
            ask_access(p)
    allow_command(command, os.getcwd(), "Bash command", "Do you want to run this command?")
    code, out = sandboxed(command, read=outside)
    if code and re.search("operation not permitted|permission denied|read-only file system", out, re.I):
        out = out[:MAX_OUTPUT - 500] + ("\nNOTE: commands can only write in the working folder, and have no access to "
                                        "secrets or network. To write elsewhere, the user can type /add-dir <folder>. Creating a Git repository or changing "
                                        "its settings or hooks: the user does it with !git init, !git config…")
    return f"Exit code {code}\n{out}"


def outside_paths(command):
    """Existing personal files or folders named by a command, outside the folders already open."""
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        words = list(lexer)
    except ValueError:
        words = []
    words += command.split()
    found = []
    for w in words:
        for part in {w, w.split("=", 1)[-1]}:
            part = re.sub(r"^(\$HOME|\$\{HOME\})(?=/|$)", "~", part)
            if not (part.startswith(("/", "~", "..")) or "/.." in part):
                continue
            try:
                p = Path(os.path.abspath(os.path.expanduser(part))).resolve()
                personal = inside(p, [HOME, *map(Path, ("/Volumes", "/Users") if MAC else ("/home", "/root", "/mnt", "/media", "/run/media"))]) and p.exists()
            except (OSError, ValueError, RuntimeError):
                continue
            known = [*roots, *readable, *(HOME / t for t in TOOLCHAINS)]
            if personal and not is_secret(p) and p not in found and not inside(p, known):
                found.append(p)
    return found


def allow_command(command, folder, title, question):
    risky = bool(RISKY.search(command))
    key = (str(folder), command)
    # Automatic only while the sandbox keeps commands in the folder and off the network.
    if trusted() == "auto" and not risky and not command_network:
        show_command(command)
    elif risky or key not in allowed_commands:
        if confirm("command", title, command, question, risky=risky,
                   always=None if risky else "Yes, and don't ask again for this exact command") == "always":
            allowed_commands.add(key)


def sandboxed(command, folder=None, timeout=120, read=(), write=()):
    env = {k: v for k, v in os.environ.items()
           if not re.search(r"KEY|TOKEN|SECRET|PASS|CREDENTIAL|AUTH|WSL_INTEROP|DBUS|_SOCK$", k, re.I)}
    env["UV_CACHE_DIR"] = os.path.join(tempfile.gettempdir(), "luna-uv") if MAC else "/tmp/luna-uv"  # the real one is read only
    code, out = run(sandbox(command, read, write, folder), env, timeout, folder, visible=True)
    if not MAC and code and out.startswith("bwrap: "):
        raise Refusal(f"Commands are disabled: the isolation does not work on this system ({out.strip()[:200]}). The user can run install.sh again to repair it.")
    return code, out


# ---------- Notes ----------

def read_notes():
    return NOTES.read_text(encoding="utf-8") if NOTES.exists() else ""


def Remember(note):
    note = " ".join(clean(note).split())[:400]
    if not note:
        raise Refusal("Empty note.")
    if browsed(history()):  # a page must not be able to leave lasting instructions
        confirm("text", "Save a note", note, "Luna read web pages in this conversation. Save this note?")
    NOTES.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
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
    tool(Read, "Reads a file: text (with line numbers), image (you will see it) or PDF.", ["path"], path="File path",
         offset={"type": "integer", "description": "First line (default 1)"},
         limit={"type": "integer", "description": "Number of lines (default 150, max 400)"},
         pages="PDF only: '2' or '3-5'"),
    tool(Data, "Exact calculations (DuckDB). Use it for EVERY total, average, VAT, comparison or amount, never Bash, "
         "Python or mental arithmetic. First call without sql: shows columns, types and warnings. Then with sql: one "
         "SELECT on tables data, data2… (one per file). French amounts and dates are already converted. "
         "One row is one record (sale, invoice, expense): count them with count(*), never with distinct dates. "
         "Without files, it is a calculator: SELECT 1280 * 0.20.", [],
         paths={"type": "array", "items": {"type": "string"}, "description": "CSV or Excel files"},
         sql="DuckDB SELECT. Example: SELECT client, sum(montant_ht) FROM data GROUP BY ALL ORDER BY 2 DESC",
         sheet="Excel sheet of the first file (default: first one)",
         save_to="Only if the user wants a file: .csv or .xlsx path that receives the whole result. "
                 "Use readable column names: AS \"Montant HT\""),
    tool(Accounting, "Accounting and finance, computed by the program. PREFER it to Data when an operation fits. "
         "On a journal or French FEC (paths: 1 file): audit (finds mistakes), trial_balance (account = prefix), account_ledger "
         "(account), income_statement (revenue, SIG, EBE, net result), monthly (revenue, costs and result by month), balance_sheet, ratios (working capital, payment times, margins), statements (all of these in one file), vat (by month), aged_customers, "
         "aged_suppliers (unpaid invoices and their age at end). reconcile (paths: journal or invoices, then bank statement or "
         "payments). Without files: loan (amount, rate, years or months, insurance), depreciation (amount, years, start = date of "
         "use, method, end = closing date if not December), investment (flows, rate: NPV, IRR), late_fee (amount, days, end = payment date; rate ONLY if the user gave it: otherwise leave it out, the official French rate is built in), break_even (amount = fixed costs, "
         "rate = variable costs in % of revenue), savings (amount, rate, years, monthly).", ["operation"],
         operation={"type": "string", "enum": finance.OPERATIONS}, paths={"type": "array", "items": {"type": "string"}},
         start="First date, 2026-01-01", end="Last date, 2026-12-31", account="Account or prefix: 512",
         amount={"type": "number"}, rate={"type": "number", "description": "In %, per year: 4.2"}, years={"type": "number"},
         months={"type": "number"}, days={"type": "number"}, insurance={"type": "number", "description": "% per year"},
         residual={"type": "number"}, monthly={"type": "number"},
         flows={"type": "array", "items": {"type": "number"}, "description": "First = investment, negative"},
         method={"type": "string", "enum": ["linear", "declining"]}, sheet="Excel sheet of the first file",
         language={"type": "string", "enum": ["en", "fr"], "description": "Language of the tables: the user's"},
         save_to="Only if the user wants a file: .xlsx"),
    tool(Tax, "Taxes, social charges, VAT or sales tax, payslips, of ANY country and currency, from the rules the user gives. Also any calculation in several "
         "steps. One rule per line, name = formula, in order. Example:\nallowance = 12570\ntaxable = max(0, salary - allowance)\n"
         "tax = round(brackets(taxable, {37700: 20%, 125140: 40%, above: 45%}))\nnet = salary - tax\n"
         "brackets: each slice at its rate, by upper limit. whole: the entire amount at the rate of its bracket. round(x) to the cents of the currency, round(x, 0) to "
         "units, round(x, 0.05) to 5 cents, floor, ceil, min, max, pick(currency, {\"USD\": 0.92, \"EUR\": 1}), a if x > 5 else b. A charge of 6% capped at 10000 of pay: min(gross, 10000) * 6%. Tax included in a price: "
         "before = round(price / (1 + 20%)). Each rate, withholding included, applies to the amount BEFORE VAT or sales tax unless the user says otherwise: say which base you used. Round each amount that is paid or printed. Put year and source after #. "
         "Rates and limits come from the user, a saved regime, a file or a web page, NOT from your memory: if they are missing, ask for them.", [],
         rules="The lines. With a saved regime: only extra lines, or nothing",
         values={"type": "object", "description": "Data of the case: {\"salary\": 60000}. Plain numbers. Replaces a constant of the same name"},
         currency="ISO code: USD, EUR, JPY, KWD… sets the decimals",
         regime="Name of a saved regime to use", save_as="Only if the user wants to keep these rules: short name with country, status and year",
         path="CSV or Excel file: the rules are applied to each line, the names of its columns, in lower case, are used in the formulas. Gives each line and the totals",
         sheet="Excel sheet", save_to="Only if the user wants a file: .xlsx"),
    tool(PDF, "Creates a PDF document (report, letter, quote) from Markdown: headings, lists, tables, bold.",
         ["path", "markdown"], path="Path ending with .pdf",
         markdown="Full text. To insert the table of a Data result, write {{result N}} on its own line (N = number "
                  "shown after RESULT): never copy its figures yourself."),
    tool(Search, "Finds an exact text (case-insensitive) in file contents or file names.", ["text"],
         text="Text to find", path="Folder or file to search in",
         target={"type": "string", "enum": ["content", "name"], "description": "Default: content"}),
    tool(Write, "Creates a text file or replaces all of its content. For CSV, Excel or PDF use Data or PDF.", ["path", "content"],
         path="File path", content="Full content"),
    tool(Edit, "Replaces one unique passage of a file you have read.", ["path", "old_text", "new_text"],
         path="File path", old_text="Exact passage to replace, without line numbers", new_text="New passage"),
    tool(Bash, f"Runs a {SHELL} command in the working folder. No network, no secrets, no writing elsewhere.", ["command"],
         command="Full command"),
    tool(Docs, "Official programming documentation, offline: " + ", ".join(library.SETS) + ". Search with query, then read a whole "
         "section with page if the extract is not enough. Use it BEFORE answering whenever a version, an option, a signature, a "
         "default value or a recent feature matters: your memory is often wrong on these.", [],
         query="Exact name (itertools.batched) or a few English keywords", language="The language of the question, among the names above: bash for Bash, even if the terminal uses another shell",
         page="Name in brackets of a result: python/library/itertools#itertools.batched",
         offset={"type": "integer", "description": "To read further"}),
    tool(Web, "Searches the web (DuckDuckGo), or reads a page. For recent facts, news, recipes, prices, documentation. "
         "Search first, then open the best pages, preferring official and well-known sources. Give their addresses.", [],
         search="Words to search, in the language of the expected pages", url="Address of a page to read",
         offset={"type": "integer", "description": "To read further into a long page"}),
    tool(Browser, "A real browser window, empty and separate from the user's own: no account, nothing kept. For sites that need clicks, forms or JavaScript; "
         "to only read or search, Web is faster. open gives the text of the page, where [12 button: Search] is element 12. Then click, or type in a "
         "field (enter: true to validate; in a list, text is the exact choice). Refuse cookies when asked. If a password, a payment, a code or a captcha is "
         "needed, stop and tell the user to do it in the window. Never order, send or publish anything that the user did not ask for.", ["action"],
         action={"type": "string", "enum": ["open", "read", "click", "type", "look", "back", "close"], "description": "look = image of the window, slow: only if the text is not enough"},
         url="open: address", element={"type": "integer", "description": "click, type: number of the element"}, text="type: the text",
         enter={"type": "boolean", "description": "type: press Enter after"}, offset={"type": "integer", "description": "read: further into a long page"}),
    tool(Actions, "Acts on this Mac: open_app (value = English name), volume (value = 0 to 100, mute, unmute, or empty to know it), music (value = play, pause, next, "
         "previous, playing; title = song, artist or album to play), create_reminder, list_reminders, create_event in the calendar. The program asks the user "
         "for confirmation. It cannot read the calendar, nor change or delete anything. Never invent a date or a time: ask.", ["action"],
         action={"type": "string", "enum": mac.NAMES}, title="Reminder, event or song", when="2026-12-31 15:00, or 2026-12-31 for a whole day",
         minutes={"type": "integer", "description": "Length of the event, default 60"}, value="See above", notes="Only details that the user gave and that are not in the title", place="Event: optional",
         into="Name of the list or calendar, only if the user names one"),
    tool(Health, "Heat, processor, graphics, memory, power and battery of this computer: now, and the history of past days. Measured by itself while Luna is open. "
         "For questions such as: is my computer hot, what does it consume.", [],
         days={"type": "integer", "description": "Days of history, today included. Default 1"}),
    tool(Remember, "Saves one line: a lasting preference or decision the user just expressed. "
         "Not for plain questions, nor to describe the current request. Never a secret.", ["note"], note="The note"),
]
FUNCTIONS = {s["function"]["name"]: f for f, s in TOOLS}
SCHEMAS = [s for _, s in TOOLS]


def schemas():
    """The model only sees the web tool while the web is on, and the documentation once it is installed."""
    hidden = {n for n, shown in (("Web", web), ("Browser", browser), ("Actions", actions and MAC), ("Docs", any(library.FOLDER.glob("*.db")))) if not shown}
    return [s for s in SCHEMAS if s["function"]["name"] not in hidden]


# Calls per request, before the model is told to conclude. Without this, it can repeat almost the same search 25 times.
ENOUGH = {"Docs": 4, "Web": 7, "Search": 8, "LS": 10, "Data": 10, "Accounting": 10, "Tax": 8, "Read": 15, "Actions": 8}


def insisting(name, args):
    """(number of calls of this tool for the current request, whether this exact one was already made)."""
    count, same, changed, answered = 0, False, False, 0
    for m in reversed(history()):
        if m.get("role") == "user":
            break
        count += m.get("tool_name") == name
        answered += m.get("role") == "tool"
        changed |= m.get("tool_name") in ("Write", "Edit", "Bash", "Actions")  # what was read may have changed
        if m.get("role") == "assistant":
            # Several calls can be made at once: those without a result yet, this one included, are not repetitions.
            made, answered = (m.get("tool_calls") or [])[:answered], 0
            same |= not changed and any(c["function"]["name"] == name and (c["function"].get("arguments") or {}) == args for c in made)
    return count, same


def call(name, args):
    """Runs a tool. Returns (result, succeeded). Rejected goes up to the caller."""
    count, same = insisting(name, args)
    try:
        if name not in FUNCTIONS:
            raise Refusal(f"Unknown tool: {name}")
        if same and name in ENOUGH:
            raise Refusal("You already made this exact call: the result is above. Use it, try something really different, or answer.")
        if count >= ENOUGH.get(name, 99) + 2:
            raise Refusal(f"{name} was used {count} times for this request: stop. Answer now with what you have, and say what you did not find.")
        result, ok = FUNCTIONS[name](**args), True
    except Rejected:
        raise
    except Exception as e:  # a damaged file or a wrong argument must not end the conversation
        result, ok = f"ERROR: {e or type(e).__name__}", False
    if ok and count + 1 >= ENOUGH.get(name, 99):
        images = getattr(result, "images", ())
        result = Media(result[:MAX_OUTPUT - 300] + f"\n\nNOTE: {name} was used {count + 1} times for this request. Answer now with what you have, and say "
                       "what you did not find.")
        result.images = images
    if len(result) > MAX_OUTPUT:
        images = getattr(result, "images", ())
        result = Media(result[:MAX_OUTPUT] + "\n… (truncated: ask for a more specific part)")
        result.images = images
    return result, ok
