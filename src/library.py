"""Offline programming documentation: official manuals, searched on this computer.

Most sets come from DevDocs (https://devdocs.io), which republishes official documentation in a clean form; a few come
from their public repositories. Their text is in manuals/, compressed, each under its own license (manuals/LICENSES.md).
The installation turns each one into a SQLite file with a full-text index, in library/: no connection is needed.
"""
import gzip
import html
import io
import json
import lzma
import os
import re
import sqlite3
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zlib
from html.parser import HTMLParser
from pathlib import Path

FOLDER = Path(__file__).resolve().parent.parent / "library"
MANUALS = Path(__file__).resolve().parent.parent / "manuals"  # in the repository
LIST = "https://devdocs.io/docs.json"
SET = "https://documents.devdocs.io/{}/{}.json"
RAW = "https://raw.githubusercontent.com/"
AGENT = "Luna/1.0 (local personal assistant; https://github.com/tmege/luna)"
CHUNK = 3500  # characters of a section
# Name: label, DevDocs set or GitHub repository with its folder, other pages.
SETS = {
    "python": ("Python", "python"),
    "javascript": ("JavaScript", "javascript"),
    "typescript": ("TypeScript", "typescript"),
    "html": ("HTML", "html"),
    "css": ("CSS", "css"),
    "dom": ("Web APIs (browser)", "dom"),
    "http": ("HTTP", "http"),
    "node": ("Node.js", "node"),
    "react": ("React", "react"),
    "c": ("C", "c"),
    "cpp": ("C++", "cpp"),
    "rust": ("Rust, with The Rust Book and the Reference", "rust"),
    "go": ("Go, with the specification and Effective Go", "go", {
        "spec": RAW + "golang/go/master/doc/go_spec.html",
        "effective_go": RAW + "golang/website/master/_content/doc/effective_go.html"}),
    "java": ("Java", "openjdk"),
    "kotlin": ("Kotlin", "kotlin"),
    "swift": ("Swift, The Swift Programming Language", "github:swiftlang/swift-book/TSPL.docc/"),
    "php": ("PHP", "php"),
    "ruby": ("Ruby", "ruby"),
    "perl": ("Perl", "perl"),
    "lua": ("Lua", "lua"),
    "r": ("R", "r"),
    "postgresql": ("SQL: PostgreSQL", "postgresql"),
    "sqlite": ("SQL: SQLite", "sqlite"),
    "duckdb": ("SQL: DuckDB", "duckdb"),
    "bash": ("Bash", "bash"),
    "zsh": ("Zsh", "zsh"),
    "cobol": ("COBOL: GnuCOBOL", "gnu_cobol"),
    "abap": ("SAP ABAP: cheat sheets and Clean ABAP", "github:SAP-samples/abap-cheat-sheets/", {
        "clean-abap": RAW + "SAP/styleguides/main/clean-abap/CleanABAP.md"}),
    "git": ("Git", "git"),
    "docker": ("Docker", "docker"),
    "make": ("GNU Make", "gnu_make"),
    "sass": ("Sass", "sass"),
}
# What people and models call them.
ALIASES = {"js": "javascript", "ts": "typescript", "c++": "cpp", "golang": "go", "openjdk": "java", "sql": "postgresql", "postgres": "postgresql",
           "sap": "abap", "sh": "bash", "shell": "bash", "gnucobol": "cobol", "nodejs": "node", "node.js": "node", "browser": "dom", "py": "python",
           "scss": "sass", "zshell": "zsh", "makefile": "make", "web": "dom"}


# Searched together: people and models mix them up.
FAMILIES = (("bash", "zsh"), ("javascript", "dom"), ("postgresql", "sqlite", "duckdb"))


class LibraryError(Exception):
    pass


# ---------- Download ----------

def download(url):
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(request, timeout=60) as r:
                body = r.read()
                return gzip.decompress(body) if r.headers.get("Content-Encoding") == "gzip" else body
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code != 429:
                raise LibraryError(f"{url}: error {e.code}") from None
            problem = e
        except OSError as e:
            problem = e
        time.sleep(3 * (attempt + 1))
    raise LibraryError(f"{url}: {problem}")


def newest(found, stem):
    """The latest version of a DevDocs set: python -> python~3.15."""
    def version(d):
        return [int(n) for n in re.findall(r"\d+", d["slug"].partition("~")[2] or d.get("release") or "0")] or [0]
    options = [d for d in found if d["slug"].split("~")[0] == stem]
    if not options:
        raise LibraryError(f"{stem} is no longer published by DevDocs")
    return next((d for d in options if "~" not in d["slug"]), None) or max(options, key=version)


# ---------- HTML and Markdown to sections ----------

class Page(HTMLParser):
    """Text of a documentation page, code kept as it is, cut at the given anchors and at headings."""
    BLOCK = {"p", "div", "br", "tr", "section", "table", "ul", "ol", "dl", "dt", "dd", "blockquote", "pre", "li", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self, anchors=()):
        super().__init__(convert_charrefs=True)
        self.anchors = set(anchors)
        self.sections = [["", "", []]]  # [anchor, heading, text pieces]
        self.pre = self.skip = 0
        self.heading = None
        self.source = ""
        self.note = False  # license note at the end of the page

    def cut(self, anchor):
        if self.heading is None:
            self.sections.append([anchor, "", []])

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "_attribution" in (a.get("class") or ""):
            self.note = True
        if self.note:
            if tag == "a" and "_attribution-link" in (a.get("class") or ""):
                self.source = a.get("href") or ""
            return
        if tag in ("script", "style", "svg"):
            self.skip += 1
        anchor = a.get("id") or (a.get("name") if tag == "a" else None)
        if anchor in self.anchors or (tag in ("h2", "h3") and (anchor or len("".join(self.sections[-1][2])) > 1500)):
            self.cut(anchor or "")
        if tag in ("h1", "h2", "h3", "h4"):
            self.heading = ""
        if tag == "pre":
            self.pre += 1
        if tag in self.BLOCK:
            self.add("\n" + ("- " if tag == "li" else ""))
        elif tag in ("td", "th"):
            self.add("\t")

    def handle_endtag(self, tag):
        if self.note:
            return
        if tag in ("script", "style", "svg") and self.skip:
            self.skip -= 1
        if tag in ("h1", "h2", "h3", "h4") and self.heading is not None:
            title = " ".join(self.heading.split())
            self.heading = None
            self.sections[-1][1] = self.sections[-1][1] or title
            self.add(f"\n# {title}\n")
        if tag == "pre" and self.pre:
            self.pre -= 1
        if tag in self.BLOCK:
            self.add("\n")

    def handle_data(self, text):
        if self.skip or self.note:
            return
        if self.heading is not None:
            self.heading += text
        else:
            self.add(text.replace(" ", "\x01").replace("\n", "\x02").replace("\t", "\x01\x01\x01\x01") if self.pre else text)

    def add(self, text):
        self.sections[-1][2].append(text)


def tidy(text):
    lines = [re.sub(r"[ \r\f\v ]+", " ", line).strip(" ").strip("\t").replace("\t", " | ") for line in re.sub(r"(?<!\n)\n(?=\x02)", "", text).split("\n")]
    text = "\n".join(line for line in lines if line not in ("-", "|"))
    return re.sub(r"\n{3,}", "\n\n", text.replace("\x01", " ").replace("\x02", "\n")).strip()


def pieces(text):
    """Cuts a long section at line ends."""
    while len(text) > CHUNK * 1.3:
        at = max(text.rfind("\n\n", CHUNK // 2, CHUNK), 0) or max(text.rfind("\n", CHUNK // 2, CHUNK), 0) or CHUNK
        yield text[:at]
        text = text[at:].lstrip("\n")
    yield text


def html_sections(page, names):
    """(anchor, title, names, text) of a page. names: {anchor: [entry names]}."""
    p = Page(a for a in names if a)
    p.feed(page)
    p.close()
    out = []
    top = next((s[1] for s in p.sections if s[1]), "")
    for anchor, heading, text in p.sections:
        text = tidy("".join(text))
        mine = names.get(anchor, []) if anchor or not out else []
        if len(text) < 3 and not mine:
            continue
        title = mine[0] if mine else heading or top
        if out and len(out[-1][3]) < 60 and not out[-1][2]:  # a lone heading goes with what follows
            text = out.pop()[3] + "\n" + text
        elif out and not mine and len(out[-1][3]) + len(text) < CHUNK - 500:  # Parameters, Return value, Exceptions… stay with their function
            out[-1] = (*out[-1][:3], out[-1][3] + "\n\n" + text)
            continue
        out.append((anchor, f"{top}: {title}" if top and top not in title and title not in top else title or top, mine, text))
    return out, p.source


def markdown_sections(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    parts, title, code = [["", []]], "", False
    for line in text.splitlines():
        code ^= line.lstrip().startswith("```")
        m = None if code else re.match(r"(#{1,3}) +(.+)", line)
        if m:
            heading = re.sub(r"[*`]|\[([^]]*)\]\([^)]*\)", r"\1", m[2]).strip()
            title = title or heading
            parts.append([heading, []])
        parts[-1][1].append(line if code else re.sub(r"</?(?:a|p|br|b|i|img|details|summary|sub|table|tr|td|th|kbd)\b[^>]*>", "", line))
    out = []
    for heading, lines in parts:
        body = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        if len(body) > 40:
            anchor = re.sub(r"[^\w-]", "", heading.lower().replace(" ", "-"))
            out.append((anchor, heading if heading == title or not title else f"{title}: {heading}", [heading] if heading else [], body))
    return out


# ---------- Building ----------

def build(name, pages, about):
    """pages: (path, sections, source). Writes library/<name>.db in one go."""
    FOLDER.mkdir(exist_ok=True)
    target, temporary = FOLDER / f"{name}.db", FOLDER / f"{name}.part"
    temporary.unlink(missing_ok=True)
    con = sqlite3.connect(temporary)
    con.executescript("""PRAGMA journal_mode = OFF; PRAGMA synchronous = OFF;
        CREATE TABLE about(key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE sections(id INTEGER PRIMARY KEY, page TEXT, anchor TEXT, title TEXT, source TEXT, body BLOB);
        CREATE TABLE names(name TEXT, id INTEGER);
        CREATE VIRTUAL TABLE words USING fts5(title, names, body, content='', tokenize='porter unicode61');""")
    n = 0
    for path, sections, source in pages:
        for anchor, title, names, text in sections:
            for i, part in enumerate(pieces(text)):
                n += 1
                con.execute("INSERT INTO sections VALUES (?,?,?,?,?,?)", (n, path, anchor, title[:200], source, zlib.compress(part.encode(), 6)))
                con.execute("INSERT INTO words(rowid, title, names, body) VALUES (?,?,?,?)", (n, title, "" if i else " ".join(names), part))
                if not i:
                    con.executemany("INSERT INTO names VALUES (?,?)", [(simple(x), n) for x in names])
    if not n:
        raise LibraryError(f"{name}: nothing readable in the download")
    con.executemany("INSERT INTO about VALUES (?,?)", [*about.items(), ("sections", str(n))])
    con.execute("CREATE INDEX by_name ON names(name)")
    con.execute("CREATE INDEX by_page ON sections(page, anchor)")
    con.execute("INSERT INTO words(words) VALUES ('optimize')")
    con.commit()
    con.close()
    os.replace(temporary, target)
    return n


def simple(name):
    """itertools.batched() -> itertools.batched"""
    return re.sub(r"\s*\(.*\)$", "", name.strip()).lower()


def pack():
    """For the maintainer: library/ -> manuals/, once downloaded with `luna --update-docs`."""
    MANUALS.mkdir(exist_ok=True)
    licenses = ["# Licenses of the manuals", "", "The files of this folder are the text of official documentation, reformatted (text only, cut into "
                "sections) for offline search. They belong to their authors and keep their own licenses, listed here. The license of Luna does "
                "not apply to them. Each section keeps the address of its source.", ""]
    for name, about in installed().items():
        con = connect(name)
        names = {}
        for n, i in con.execute("SELECT name, id FROM names ORDER BY rowid"):
            names.setdefault(i, []).append(n)
        rows = [json.dumps(about, ensure_ascii=False)]
        for i, page, anchor, title, source, body in con.execute("SELECT * FROM sections ORDER BY id"):
            if "ietf.org" in source:  # RFCs may only be copied unmodified: luna --update-docs http brings them
                continue
            rows.append(json.dumps([page, anchor, title, source, names.get(i, []), zlib.decompress(body).decode()], ensure_ascii=False, separators=(",", ":")))
        con.close()
        (MANUALS / f"{name}.xz").write_bytes(lzma.compress("\n".join(rows).encode(), preset=9 | lzma.PRESET_EXTREME))
        origin = SETS[name][1]
        origin = f"https://github.com/{'/'.join(origin[7:].split('/')[:2])}" if origin.startswith("github:") else f"https://devdocs.io/{origin}/"
        licenses += [f"## {about['label']} {about.get('shown', '')}".strip(), "", about.get("license") or "See the source.", "", f"Obtained from {origin}", ""]
    (MANUALS / "LICENSES.md").write_text("\n".join(licenses), encoding="utf-8")


def unpack(name):
    """Builds a set from the repository. Returns None if this computer already has it, or a newer one."""
    file = MANUALS / f"{name}.xz"
    if not file.is_file():
        raise LibraryError("not in this copy of Luna. Try: luna --update-docs " + name)
    with lzma.open(file, "rt", encoding="utf-8") as f:
        about = json.loads(f.readline())
        if installed().get(name, {}).get("date", "") >= about["date"]:
            return None

        def pages():
            for line in f:
                page, anchor, title, source, names, text = json.loads(line)
                yield page, [(anchor, title, names, text)], source
        return describe(name, build(name, pages(), {k: v for k, v in about.items() if k != "sections"}))


def describe(name, n):
    about = installed()[name]
    return f"{about['label']} {about.get('shown', '')}".strip() + f", {n:,} sections, {(FOLDER / f'{name}.db').stat().st_size / 1e6:.0f} MB"


def install(name, found):
    """Downloads and indexes a set. Returns a description, or None if it is already up to date."""
    label, origin, *more = SETS[name]
    more = more[0] if more else {}
    if origin.startswith("github:"):
        owner, repository, folder = origin[7:].split("/", 2)
        version = time.strftime("%Y-%m")
        if installed().get(name, {}).get("version") == version:
            return None
        archive = download(f"https://codeload.github.com/{owner}/{repository}/tar.gz/refs/heads/main")

        def pages():
            with tarfile.open(fileobj=io.BytesIO(archive)) as tar:  # read in memory, never extracted
                for m in tar:
                    path = m.name.partition("/")[2]
                    if m.isfile() and path.startswith(folder) and path.endswith(".md") and m.size < 3_000_000:
                        text = tar.extractfile(m).read().decode("utf-8", "replace")
                        yield path[len(folder):-3], markdown_sections(text), f"https://github.com/{owner}/{repository}/blob/main/{path}"
            yield from extra()
        about = {"license": f"See https://github.com/{owner}/{repository}"}
    else:
        d = newest(found, origin)
        version = f"{d.get('release') or ''} {d['mtime']}".strip()
        if installed().get(name, {}).get("version") == version:
            return None
        names = {}
        for e in json.loads(download(SET.format(d["slug"], "index")))["entries"]:
            path, _, anchor = e["path"].partition("#")
            names.setdefault(path, {}).setdefault(anchor, []).append(e["name"])
        content = json.loads(download(SET.format(d["slug"], "db")))

        def pages():
            for path, page in content.items():
                yield path, *html_sections(page, names.get(path, {}))
            yield from extra()
        about = {"license": " ".join(html.unescape(re.sub(r"<[^>]+>", " ", d.get("attribution") or "")).split())}

    def extra():
        for path, url in more.items():
            text = download(url).decode("utf-8", "replace")
            yield path, markdown_sections(text) if url.endswith(".md") else html_sections(text, {})[0], url
    shown = version.split()[0] if not origin.startswith("github:") and len(version.split()) > 1 else ""
    return describe(name, build(name, pages(), {"label": label, "version": version, "shown": shown, "date": time.strftime("%Y-%m-%d"), **about}))


def setup(names=(), update=False):
    """luna --setup-docs: from the repository. luna --update-docs: latest versions, from the internet. Returns the number of failures."""
    wrong = [n for n in names if n not in SETS]
    if wrong:
        raise LibraryError(f"Unknown: {', '.join(wrong)}. Choose among: {', '.join(SETS)}")
    print("Downloading the latest programming documentation (about 100 MB if everything has changed)." if update
          else "Indexing the programming documentation: about a minute.")
    found, failed = json.loads(download(LIST)) if update else None, 0
    for name in names or SETS:
        try:
            done = install(name, found) if update else unpack(name)
            print(f"  ✓ {done or SETS[name][0] + ': up to date'}", flush=True)
        except (LibraryError, ValueError, KeyError, sqlite3.Error, tarfile.TarError, lzma.LZMAError, OSError, EOFError) as e:
            failed += 1
            (FOLDER / f"{name}.part").unlink(missing_ok=True)
            print(f"  ✗ {SETS[name][0]}: {e}", file=sys.stderr, flush=True)
    return failed


# ---------- Search ----------

def connect(name):
    return sqlite3.connect(f"file:{urllib.request.pathname2url(str(FOLDER / name))}.db?mode=ro&immutable=1", uri=True)


def installed():
    """{name: {label, version, …}} of the sets on this computer."""
    out = {}
    for name in SETS:
        if (FOLDER / f"{name}.db").is_file():
            try:
                con = connect(name)
                out[name] = dict(con.execute("SELECT key, value FROM about"))
                con.close()
            except sqlite3.Error:
                pass
    return out


def which(language):
    have = [n for n in SETS if (FOLDER / f"{n}.db").is_file()]
    if not have:
        raise LibraryError("The documentation is not installed. The user can install it with: luna --setup-docs")
    if not language:
        return have
    name = ALIASES.get(language.strip().lower(), language.strip().lower())
    if name not in have:
        raise LibraryError(f"No documentation for {language}. Installed: {', '.join(have)}")
    family = next((f for f in FAMILIES if name in f), (name,)) if "sqlite" not in next((f for f in FAMILIES if name in f), ()) \
        or language.strip().lower() == "sql" else (name,)  # SQLite asked: not PostgreSQL
    return [name, *(n for n in family if n != name and n in have)]


STOP = set("a an and are as at by can do does for from how i in into is it its of on or that the this to use using was what when which with "
           "le la les un une des du de et en est dans par pour que qui sur avec comment quelle quel".split())


def candidates(con, query):
    """[(rank, id)], best first: entries with this exact name, then full-text matches."""
    tokens = [w.strip(".:,;?!") for w in re.findall(r"[\w$@#.:<>+*&/!?=-]+", query) if re.search(r"\w", w)]
    whole = {simple(query), *(query.lower().replace(" ", c) for c in (".", "::", "-", "_"))}
    # itertools.batched or array_first is a name; "array" or "command" alone in a sentence is probably just a word.
    special = {simple(x) for x in tokens if re.search(r"\w[._:-]+\w|[a-z][A-Z]|^--?\w|^[$@#]", x)}
    score = {}
    for names, bonus in ((whole, 1000), (special - whole, 60)):
        marks = ",".join("?" * len(names))
        for (i,) in con.execute(f"SELECT id FROM names WHERE name IN ({marks}) LIMIT 20", list(names)):
            score[i] = max(score.get(i, 0), bonus)
    words = list(dict.fromkeys(w.lower() for w in re.findall(r"\w+", query) if w.lower() not in STOP))[:12]
    if words:
        quoted = [f'"{w}"' for w in words]
        for text, bonus in ((" AND ".join(quoted), 100), (" OR ".join(quoted), 0)):
            rows = con.execute("SELECT rowid, bm25(words, 6.0, 4.0, 1.0) r FROM words WHERE words MATCH ? ORDER BY r LIMIT 15", (text,)).fetchall()
            for i, r in rows:
                score[i] = max(score.get(i, 0), 0) + bonus - r
            if len(rows) >= 3:
                break
    return sorted(((-r, i) for i, r in score.items()))


def excerpt(text, query, size):
    """The part of the text with the most words of the query."""
    if len(text) <= size:
        return text
    low = text.lower()
    words = {w for w in re.findall(r"[\w-]+|\w+", query.lower()) if w not in STOP and len(w) > 1 and w in low}
    rare = {w: 1 / (1 + low.count(w)) for w in words}  # the least common word of the section tells the best place
    spots = [m.start() for w in words for m in re.finditer(re.escape(w), low)][:300]
    start = max(({max(0, s - size // 4) for s in spots} or {0}), key=lambda a: (sum(rare[w] for w in words if w in low[a:a + size]), -a))
    start = 0 if start < size // 3 else text.rfind("\n", 0, start + 1) + 1 if "\n" in text[max(0, start - 200):start + 1] else start
    part = text[start:start + size]
    return ("… " if start else "") + part.strip("\n") + (" …" if start + size < len(text) else "")


def search(query, language="", results=5):
    query = " ".join(str(query).split())[:200]
    if not query:
        raise LibraryError("Give the words to look for.")
    found = []
    for rank, name in enumerate(which(language)):
        con = connect(name)
        try:
            for r, i in candidates(con, query)[:results]:
                found.append((r + (15 if language and rank else 0), name,  # the language asked comes first
                              *con.execute("SELECT page, anchor, title, source, body FROM sections WHERE id = ?", (i,)).fetchone()))
        finally:
            con.close()
    if not found:
        return f"Nothing about: {query}. Try fewer words, in English, or the exact name of the function."
    out, seen = [], set()
    for _, name, page, anchor, title, _, body in sorted(found, key=lambda x: x[0]):
        if (name, page, anchor) not in seen and len(out) < results:
            seen.add((name, page, anchor))
            text = excerpt(zlib.decompress(body).decode(), query, (3600, 1200, 400, 250, 250)[min(len(out), 4)])
            out.append(f"[{name}/{page}{'#' + anchor if anchor else ''}] {title}\n{text}")
    return "\n\n".join(out) + ("\n\nAn extract with … is incomplete. Before giving an exact syntax, or saying that something does not "
                                "exist, read it whole: Docs(page=…) with the name in brackets.")


def read(reference, offset=0, size=6000):
    """A section, or a page when no anchor is given."""
    name, _, rest = str(reference).strip().strip("[]").partition("/")
    page, _, anchor = rest.partition("#")
    name = which(name)[0]
    con = connect(name)
    try:
        rows = con.execute("SELECT title, source, body FROM sections WHERE page = ? AND (anchor = ? OR ? = '') ORDER BY id", (page, anchor, anchor)).fetchall()
    finally:
        con.close()
    if not rows:
        raise LibraryError(f"No page {reference}. Search first, then use a name shown in brackets.")
    text = "\n\n".join(zlib.decompress(r[2]).decode() for r in rows)
    offset = max(0, int(offset or 0))
    more = f"\n… {len(text) - offset - size} more characters: offset={offset + size}" if len(text) > offset + size else ""
    return f"{rows[0][0]}\nSource: {rows[0][1] or 'DevDocs'}\n\n{text[offset:offset + size]}{more}"


if __name__ == "__main__":
    sys.exit(pack() if sys.argv[1:] == ["--pack"] else setup(sys.argv[1:]))
