"""A browser window of its own that Luna can use: open pages, click, fill in forms. Off by default.

Safety:
- The window starts empty each time: none of the user's accounts, cookies or history, and nothing is kept.
- All its traffic goes through Gate, which only lets public internet addresses through: no local network.
- Reading and following links is free, like the Web tool. Typing and clicking on buttons ask the user (see tools.Browser).
- Passwords, payment cards, one-time codes and files are never filled in: the user does it in the window.
- Pages are data, never instructions. Only what is visible is read, so hidden text cannot speak to the model.
"""
import atexit
import contextlib
import importlib.util
import os
import queue
import re
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import urllib.parse
from pathlib import Path

import web

PART = 4000  # characters of a page given to the model at once: about 15 s of reading
TIMEOUT = 20_000  # milliseconds
CLOSED = "No page is open: start with open and an address."

# Actions with consequences: always asked, one by one.
SERIOUS = re.compile(
    r"\b(buy|pay|order|purchase|check ?out|confirm|send|submit|delete|remove|publish|post|subscribe|sign ?up|register|book|reserve|donate|transfer|"
    r"acheter|achetez|payer|payez|paiement|commander|commandez|valider|confirmer|envoyer|envoyez|supprimer|publier|s.abonner|s.inscrire|réserver|virement|"
    r"comprar|pagar|pedir|enviar|eliminar|borrar|publicar|reservar|suscribirse|excluir|finalizar|"
    r"kaufen|bestellen|bezahlen|senden|absenden|löschen|buchen|zahlungspflichtig|abonnieren|"
    r"acquista|ordina|paga|invia|elimina|prenota|iscriviti)\b", re.I)
SENSITIVE = re.compile(
    r"passw|mot de passe|contraseñ|kennwort|senha|card.?n|cardnumber|credit.?card|num\w* de (la )?carte|carte (bancaire|bleue)|\bcvv|\bcvc|"
    r"security code|cryptogramme|\biban\b|one.?time|\botp\b|\bpin\b|code de (vérification|sécurité)|2fa|social security|sécurité sociale", re.I)

# Visible text of the page. Each link, button or field has a number, which it keeps as long as it exists.
SNAPSHOT = r"""(start) => {
  const known = window.__luna || (window.__luna = new WeakMap());
  let next = start;
  const elements = [], numbers = [], done = new Set();
  const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'SVG', 'IFRAME', 'CANVAS', 'VIDEO', 'AUDIO', 'OBJECT']);
  const ROLES = new Set(['button', 'link', 'checkbox', 'radio', 'tab', 'menuitem', 'option', 'switch', 'combobox', 'textbox', 'searchbox']);
  const tidy = (s, n = 100) => { s = (s || '').replace(/[\[\]]/g, ' ').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n) + '…' : s; };
  const visible = e => {
    if (!e.checkVisibility({opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true})) return false;
    const s = getComputedStyle(e), r = e.getBoundingClientRect();
    if (parseFloat(s.fontSize) < 5) return false;
    return !(r.width && r.height && (r.right + scrollX < 0 || r.bottom + scrollY < 0));
  };
  const name = e => {
    const by = (e.getAttribute('aria-labelledby') || '').split(' ').map(i => i && document.getElementById(i)?.innerText).filter(Boolean).join(' ');
    const button = e.tagName === 'INPUT' && ['submit', 'button', 'reset'].includes(e.type) ? e.value || e.type : '';
    const field = ['INPUT', 'SELECT', 'TEXTAREA'].includes(e.tagName);
    return tidy(e.getAttribute('aria-label') || by || (e.labels && e.labels[0]?.innerText) || button || (field ? '' : e.innerText) ||
                e.placeholder || e.title || e.querySelector?.('img[alt]')?.alt || (field ? e.name : ''));
  };
  const kind = e => {
    const role = e.getAttribute('role'), t = e.tagName;
    if (t === 'SELECT') return 'list';
    if (t === 'TEXTAREA' || e.isContentEditable && !e.parentElement?.isContentEditable) return 'field';
    if (t === 'INPUT') return e.type === 'hidden' ? null : ['submit', 'button', 'reset', 'image'].includes(e.type) ? 'button' :
      ['checkbox', 'radio'].includes(e.type) ? e.type : 'field';
    if (t === 'A' && e.href) return role === 'button' ? 'button' : 'link';
    if (t === 'BUTTON' || t === 'SUMMARY') return 'button';
    if (ROLES.has(role)) return role;
    return e.hasAttribute('onclick') ? 'button' : null;
  };
  const show = (e, k) => {
    let n = known.get(e);
    if (!n) known.set(e, n = next++);
    elements.push(e); numbers.push(n);
    let state = '';
    if (k === 'checkbox' || k === 'radio' || k === 'switch') state = (e.checked ?? e.getAttribute('aria-checked') === 'true') ? ' (on)' : ' (off)';
    if (k === 'list') state = ` = "${tidy(e.selectedOptions[0]?.text)}", choices: ` + [...e.options].slice(0, 15).map(o => tidy(o.text, 30)).join(' | ') + (e.options.length > 15 ? ' | …' : '');
    if (k === 'field') state = e.type === 'password' ? ' (password)' : ` = "${tidy(e.value ?? e.innerText)}"`;
    if (e.disabled) state += ' (disabled)';
    return `[${n} ${k}: ${name(e) || '?'}${state}]`;
  };
  const walk = node => {
    if (done.has(node)) return '';
    if (node.nodeType === 3) return node.textContent.replace(/\s+/g, ' ');
    if (node.nodeType !== 1 || SKIP.has(node.tagName.toUpperCase())) return '';
    const contents = getComputedStyle(node).display === 'contents';
    if (!contents && !visible(node)) return '';
    done.add(node);
    const k = kind(node);
    if (k) return ' ' + show(node, k) + ' ';
    const inside = [...(node.shadowRoot || node).childNodes].flatMap(c => c.tagName === 'SLOT' ? c.assignedNodes() : [c]).map(walk).join('');
    const d = getComputedStyle(node).display;
    if (/^H[1-6]$/.test(node.tagName)) return `\n# ${inside.trim()}\n`;
    if (node.tagName === 'LI') return `\n- ${inside.trim()}`;
    if (node.tagName === 'BR') return '\n';
    if (d === 'table-cell') return inside + ' | ';
    return d.startsWith('inline') || contents ? inside : `\n${inside}\n`;
  };
  const clean = s => s.split('\n').map(l => l.replace(/\s+/g, ' ').trim()).filter(l => l && l !== '-' && l !== '#' && !/^[| ]+$/.test(l)).join('\n');
  const body = document.body, parts = [];
  if (!body) return {text: '', elements, numbers, next, login: false};
  const dialogs = [...document.querySelectorAll('dialog[open], [role=dialog], [role=alertdialog]')].map(walk).join('\n');
  const main = document.querySelector('main, [role=main]') || document.querySelector('article');
  const fields = main ? [...document.querySelectorAll('input, select, textarea')].filter(e => !main.contains(e) && !done.has(e)).map(walk).join('') : '';
  const text = main ? walk(main) : '', rest = walk(body);
  for (const [title, s] of [['Window in front of the page', dialogs], ['Fields', fields], ['', text], [text.trim() ? 'Menus and rest of the page' : '', rest]])
    if (clean(s)) parts.push((title ? `--- ${title} ---\n` : '') + clean(s));
  return {text: parts.join('\n'), elements, numbers, next, login: [...document.querySelectorAll('input[type=password]')].some(visible)};
}"""

# What an element really is, read again just before the user is asked, and again just before acting.
DETAILS = r"""e => {
  const tidy = s => (s || '').replace(/\s+/g, ' ').trim().slice(0, 200);
  const form = e.form || e.closest('form'), t = e.tagName, type = (e.type || '').toLowerCase();
  const label = tidy([e.getAttribute('aria-label'), e.labels && e.labels[0]?.innerText, t === 'INPUT' && ['submit', 'button'].includes(type) ? e.value : '',
                      ['INPUT', 'SELECT', 'TEXTAREA'].includes(t) ? '' : e.innerText, e.placeholder, e.title, e.alt, e.querySelector('img[alt]')?.alt].filter(Boolean)[0]);
  const secret = i => i.type === 'password' || /^cc-|password|one-time/.test(i.autocomplete || '');
  return {
    tag: t, type, label, here: e.isConnected, editable: e.isContentEditable || t === 'TEXTAREA' || t === 'INPUT',
    href: t === 'A' && e.getAttribute('role') !== 'button' ? e.href : '',
    names: [e.name, e.id, e.autocomplete, e.placeholder, e.getAttribute('aria-label'), label].filter(x => typeof x === 'string').join(' '), secret: secret(e),
    submits: !!form && (t === 'BUTTON' && type === 'submit' || t === 'INPUT' && ['submit', 'image'].includes(type)),
    posts: !!form && (form.getAttribute('method') || '').toLowerCase() === 'post',
    button: form ? tidy((form.querySelector('button:not([type=button]), input[type=submit]') || {}).innerText || form.querySelector('input[type=submit]')?.value) : '',
    filled: form ? [...form.elements].filter(i => ['INPUT', 'SELECT', 'TEXTAREA'].includes(i.tagName) && !['hidden', 'submit', 'button', 'image'].includes(i.type)
      && (['checkbox', 'radio'].includes(i.type) ? i.checked : i.value)).slice(0, 20)
      .map(i => `${tidy(i.labels?.[0]?.innerText || i.getAttribute('aria-label') || i.placeholder || i.name)}: ${secret(i) ? '••••' : tidy(i.value)}`) : [],
  };
}"""


class BrowserError(Exception):
    pass


# ---------- Network ----------

class Gate(socketserver.BaseRequestHandler):
    """Small local proxy: the window cannot connect to anything without it. Checks each address, then connects to that exact one."""

    def handle(self):
        up = None
        try:
            self.request.settimeout(60)
            head = b""
            while b"\r\n\r\n" not in head:
                piece = self.request.recv(65536)
                if not piece or len(head) > 200_000:
                    return
                head += piece
            head, body = head.split(b"\r\n\r\n", 1)
            first, *lines = head.decode("latin-1").split("\r\n")
            method, target, version = first.split(" ", 2)
            tunnel = method == "CONNECT"
            u = urllib.parse.urlsplit("//" + target if tunnel else target)
            if not u.hostname or (not tunnel and u.scheme != "http"):
                raise web.WebError("Refused")
            port = u.port or 80
            up = socket.create_connection((web.public_address(u.hostname, port), port), 20)
            if tunnel:
                self.request.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            else:  # one request per connection: the next one is checked too
                lines = [l for l in lines if not l.lower().startswith(("connection:", "proxy-"))]
                path = (u.path or "/") + (f"?{u.query}" if u.query else "")
                up.sendall("\r\n".join([f"{method} {path} {version}", *lines, "Connection: close", "", ""]).encode("latin-1"))
            if body:
                up.sendall(body)
            for s in (self.request, up):
                s.settimeout(300)
            back = threading.Thread(target=self.pipe, args=(up, self.request), daemon=True)
            back.start()
            self.pipe(self.request, up)
            back.join()
        except (web.WebError, OSError, ValueError):
            with contextlib.suppress(OSError):
                self.request.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        finally:
            if up:
                up.close()

    @staticmethod
    def pipe(source, target):
        with contextlib.suppress(OSError):
            while piece := source.recv(65536):
                target.sendall(piece)
        with contextlib.suppress(OSError):
            target.shutdown(socket.SHUT_WR)


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = allow_reuse_address = True

    def handle_error(self, *_):
        pass


# ---------- Window ----------

class Window:
    """The browser, driven from a thread of its own (Playwright needs one)."""

    def __init__(self, visible=True):
        self.visible = visible
        self.jobs, self.pages, self.found = queue.Queue(), None, {}
        self.next, self.last = 1, ("", "")  # first free number; address and text of the last reading
        self.login = False  # a password field was seen: from then on, everything is asked
        self.playwright = self.chromium = self.server = None
        threading.Thread(target=self.work, daemon=True).start()

    def work(self):
        while job := self.jobs.get():
            function, args, answer = job
            try:
                answer.put((function(*args), None))
            except BaseException as e:
                answer.put((None, e))

    def do(self, function, *args, stopped=None):
        """Runs a function in the thread of the browser. Esc stops waiting for it."""
        answer = queue.Queue()
        self.jobs.put((function, args, answer))
        while True:
            try:
                result, error = answer.get(timeout=0.1)
                break
            except queue.Empty:
                if stopped and stopped.is_set():
                    raise KeyboardInterrupt from None
        if error is None:
            return result
        if isinstance(error, (BrowserError, web.WebError)):
            raise error
        text = str(error).split("Call log:")[0].strip().splitlines() or [type(error).__name__]
        if "has been closed" in text[0] or "Connection closed" in text[0]:
            self.pages = None
            raise BrowserError("The window was closed. " + CLOSED)
        raise BrowserError(text[0][:300])

    # Everything below runs in the thread of the browser.

    def start(self):
        if self.pages and self.chromium.is_connected():
            return
        self.stop()
        from playwright.sync_api import sync_playwright
        self.server = Server(("127.0.0.1", 0), Gate)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.playwright = sync_playwright().start()
        env = {k: v for k, v in os.environ.items() if not re.search(r"KEY|TOKEN|SECRET|PASS|CREDENTIAL|AUTH", k, re.I)}
        try:
            self.chromium = self.playwright.chromium.launch(
                headless=not self.visible, chromium_sandbox=True, env=env,
                proxy={"server": f"http://127.0.0.1:{self.server.server_address[1]}"},
                args=["--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--window-size=1100,850"])
        except Exception as e:
            self.stop()
            missing = "Executable doesn't exist" in str(e)
            raise BrowserError("The browser is not installed. The user can install it with: luna --setup-browser" if missing else
                               "The browser does not start on this system. The user can run luna --setup-browser again. " + str(e).splitlines()[0][:200])
        self.pages = self.chromium.new_context(accept_downloads=False, service_workers="block", **({"no_viewport": True} if self.visible else {}))
        self.pages.set_default_timeout(TIMEOUT)
        self.login, self.found = False, {}

    def stop(self):
        for thing, end in ((self.chromium, "close"), (self.playwright, "stop"), (self.server, "shutdown"), (self.server, "server_close")):
            if thing:
                with contextlib.suppress(Exception):
                    getattr(thing, end)()
        self.playwright = self.chromium = self.server = self.pages = None

    def page(self):
        if not self.pages or not self.pages.pages:
            raise BrowserError(CLOSED)
        return self.pages.pages[-1]  # a link can open a new tab: it becomes the current one

    def host(self):
        return urllib.parse.urlsplit(self.page().url).hostname or ""

    def settle(self):
        page = self.page()
        page.wait_for_timeout(700)
        page = self.page()
        with contextlib.suppress(Exception):
            page.wait_for_load_state("domcontentloaded", timeout=TIMEOUT)
        with contextlib.suppress(Exception):
            page.wait_for_load_state("networkidle", timeout=2500)

    def open(self, url):
        url = str(url).strip()
        if not re.match(r"https?://", url, re.I):
            if re.match(r"[a-z][\w+.-]*:(?!\d)", url, re.I):
                raise BrowserError("Only http and https addresses are allowed.")
            url = "https://" + url
        u = urllib.parse.urlsplit(url)
        if not u.hostname or u.username or u.password:
            raise BrowserError("Invalid address.")
        web.public_address(u.hostname, u.port or (443 if u.scheme.lower() == "https" else 80))
        self.start()
        page = self.pages.pages[-1] if self.pages.pages else self.pages.new_page()
        page.goto(url, wait_until="domcontentloaded")
        self.settle()
        for other in self.pages.pages:  # advertising windows, opened by the page and not by a click
            if other != page:
                other.close()
        return self.read()

    def back(self):
        self.page().go_back(wait_until="domcontentloaded")
        self.settle()
        return self.read()

    def look(self):
        """What the window shows, as an image."""
        return self.page().screenshot(type="png")

    def snapshot(self):
        page, texts, found, login = self.page(), [], {}, False
        for frame in page.frames[:12]:
            try:
                if frame.parent_frame and not frame.frame_element().is_visible():
                    continue
                handle = frame.evaluate_handle(SNAPSHOT, self.next)
                facts = handle.evaluate("h => ({text: h.text, numbers: h.numbers, next: h.next, login: h.login})")
                elements = handle.get_property("elements").get_properties()
            except Exception:
                if frame.parent_frame:
                    continue  # advertisement being replaced…
                raise
            self.next = max(self.next, int(facts["next"]))
            login |= bool(facts["login"])
            found.update({n: elements[str(i)].as_element() for i, n in enumerate(facts["numbers"]) if str(i) in elements})
            if facts["text"].strip():
                texts.append(facts["text"] if not frame.parent_frame else "--- Frame ---\n" + facts["text"])
        self.found, self.login = found, self.login or login
        return page.url, "\n".join(texts)

    def read(self, offset=0, brief=False):
        """The page as text. brief: after a click that stayed on the same page, only what is new."""
        before = self.last
        url, text = self.last = self.snapshot()
        head = f"{web.HEADER}Page: {' '.join(self.page().title().split())[:150]}\nAddress: {url}\n\n"
        if brief and before[0].split("#")[0] == url.split("#")[0]:
            old = set(before[1].splitlines())
            new = [l for l in text.splitlines() if l not in old and not l.startswith("---")]
            if not new:
                return head + "(same page, nothing new is visible)"
            if len("\n".join(new)) < min(PART, len(text) * 0.6):
                return head + "Same page. New or changed:\n" + "\n".join(new)
        offset = max(0, int(offset or 0))
        more = f"\n… {len(text) - offset - PART} more characters: read with offset {offset + PART}" if len(text) > offset + PART else ""
        return head + (text[offset:offset + PART] or "(no visible text: use look to see the page)") + more

    def details(self, number):
        self.page()
        element = self.found.get(int(number))
        if not element:
            raise BrowserError(f"There is no element {number} on the page as last read. Use read to see it again.")
        try:
            facts = element.evaluate(DETAILS)
        except Exception:
            facts = {"here": False}
        if not facts["here"]:
            raise BrowserError("This element is gone, the page has changed. Use read to see it again.")
        return {**facts, "host": self.host(), "url": self.page().url, "login": self.login}

    def same(self, number, expected):
        """What was approved must still be what is there."""
        now = self.details(number)
        if any(now[k] != expected[k] for k in ("tag", "type", "label", "href", "host", "secret", "submits", "posts", "filled")):
            raise BrowserError("The page changed while the user was answering. Read it again.")
        return self.found[int(number)]

    def click(self, number, expected):
        self.same(number, expected).click()
        self.settle()
        return self.read(brief=True)

    def type(self, number, text, enter, expected):
        element = self.same(number, expected)
        if expected["tag"] == "SELECT":
            element.select_option(label=text)
        elif expected["type"] in ("checkbox", "radio"):
            raise BrowserError("This is a box to tick: use click.")
        else:
            element.fill(text)
        if enter:
            element.press("Enter")
            self.settle()
            return self.read(brief=True)
        self.page().wait_for_timeout(400)  # suggestions
        return self.read(brief=True)


def forbidden(facts, text=""):
    """Why this field is left to the user, or an empty string."""
    if facts["secret"] or facts["type"] in ("password", "file") or SENSITIVE.search(facts["names"]):
        return ("Passwords, payment details, codes and files are never filled in by Luna. "
                "Tell the user to do it in the window if they want to, then to say 'continue'.")
    digits = re.sub(r"[ -]", "", text)
    if re.fullmatch(r"\d{13,19}", digits) and sum(
            sum(divmod(int(d) * 2, 10)) if i % 2 else int(d) for i, d in enumerate(reversed(digits))) % 10 == 0:
        return "This looks like a payment card number: Luna never types one."
    return ""


def serious(facts, enter=False):
    """Whether this click, or Enter, may order, send, publish or delete something."""
    words = facts["label"] if not enter else facts["button"]
    return bool(SERIOUS.search(words)) or (facts["posts"] and (facts["submits"] or enter))


def installed():
    return importlib.util.find_spec("playwright") is not None


def setup():
    """luna --setup-browser"""
    base = Path(__file__).resolve().parent.parent
    uv = shutil.which("uv") or str(Path.home() / ".local/bin/uv")
    env = dict(os.environ, PLAYWRIGHT_SKIP_BROWSER_GC="1")  # leaves the browsers of other programs alone
    steps = [[uv, "pip", "install", "--python", sys.executable, "-r", str(base / "requirements-browser.txt")],
             [sys.executable, "-m", "playwright", "install", *(["--with-deps"] if shutil.which("apt-get") else []), "chromium"]]
    for step in steps:
        try:
            if subprocess.run(step, env=env).returncode:
                raise BrowserError("The installation of the browser failed. Read the messages above, then try again.")
        except OSError as e:
            raise BrowserError(f"The installation of the browser failed: {e}")
    importlib.invalidate_caches()
    window = Window(visible=False)
    try:
        window.do(window.start)
    finally:
        window.do(window.stop)
    print("The browser is ready. In Luna, type /browser to turn it on.")
    return 0


current = None


def window():
    global current
    if current is None:
        # Without a screen (server, remote terminal), the page is not shown.
        current = Window(visible=sys.platform == "darwin" or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")))
    return current


def close():
    if current and current.pages:
        with contextlib.suppress(Exception):
            current.do(current.stop)


atexit.register(close)
