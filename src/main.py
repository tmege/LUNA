"""Luna: terminal interface."""
import argparse
import contextlib
import ctypes
import os
import re
import select
import stat
import sys
import termios
import threading
import time
import tty
from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.application import Application
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.filters import Condition, completion_is_selected
from prompt_toolkit.formatted_text import FormattedText
from prompt_toolkit.input.ansi_escape_sequences import ANSI_SEQUENCES
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import Layout, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.output import create_output
from prompt_toolkit.renderer import Renderer
from prompt_toolkit.styles import Style
from rich.console import Console, Group
from rich.live import Live
from rich.live_render import LiveRender
from rich.markdown import Heading, Markdown
from rich.padding import Padding
from rich.panel import Panel
from rich.rule import Rule
from rich.segment import Segment, Segments
from rich.table import Table
from rich.text import Text

import agent as core
import browser
import data
import library
import monitor
import tools
import verify
import voice
from tools import clean

ACCENT = "#8b5cf6"
BANNER = r"""
      _,.--"/
    ,/ /  ,'   ·   __         __  __     __   __     ______
   / /   /   ✦    /\ \       /\ \/\ \   /\ "-.\ \   /\  __ \
  | |   |         \ \ \____  \ \ \_\ \  \ \ \-.  \  \ \  __ \
   \ \   \    ·    \ \_____\  \ \_____\  \ \_\\"\_\  \ \_\ \_\
    `\ \_ `-..__,   \/_____/   \/_____/   \/_/ \/_/   \/_/\/_/
      `-.\___.-'""".strip("\n")
LETTERS = (18, 29, 40, 52)  # where each letter of the name begins, to shade its left side


def logo(width):
    """The moon and the name, both in relief: bright in front, dark on the sides. One line in a narrow window."""
    lines = BANNER.split("\n")
    if width <= (wide := max(map(len, lines))):
        return Text("  ☾ LUNA", f"bold {ACCENT}")

    def between(light, dark, part):
        return "#" + "".join(f"{round(a + (b - a) * part):02x}" for a, b in zip(light, dark))
    out = Text(no_wrap=True)
    for y, line in enumerate(lines):
        for x, c in enumerate(line):
            part = min(1, (x / wide + y / len(lines)) / 1.6)
            if x < LETTERS[0]:
                side = y == 6 or (y and not line[:x].strip())
            else:
                side = y == 5 or x - max(0, y - 3) in LETTERS or (x, y) == (LETTERS[1] + 4, 2)
            if c in "✦·":
                style = "#fde68a"
            elif side:
                style = between((124, 58, 237), (91, 33, 182), part)
            else:
                style = "bold " + between((221, 214, 254), (167, 139, 250), part)
            out.append(c, style)
        out.append("\n" if y < len(lines) - 1 else "")
    return out


DICTATED = "\n\n[Message dictated by voice"
COMMANDS = {
    "/help": "Show commands and shortcuts",
    "/add-dir": "Let Luna work in another folder too: /add-dir <folder>",
    "/actions": "Let Luna act on this Mac: apps, reminders, calendar, volume, music (on or off)",
    "/alerts": "Show or hide the warnings about heat, memory, processor and battery",
    "/browser": "Give Luna a separate browser window: click, fill in forms (on or off)",
    "/clear": "Start a new conversation",
    "/compact": "Summarize the conversation to free up context",
    "/context": "Show context usage",
    "/init": "Create a LUNA.md file with instructions for this folder",
    "/memory": "Show saved notes",
    "/mode": "Choose what Luna may do without asking",
    "/model": "Switch model: choose in the list, or /model <name>",
    "/resume": "Resume a past conversation from this folder",
    "/think": "Turn thinking on or off (slower, better on hard problems)",
    "/undo": "Undo Luna's last file edit",
    "/web": "Turn web search on or off (off at start, unless set in config.local.json)",
    "/verify": "Automatic tests after code edits: on, off, or a command to use here",
    "/voice": "Turn the microphone on or off: say \"Hey Luna\", then your request",
    "/exit": "Quit",
}
SPINNER = "·✢✳✶✻✽✻✶✳✢"
console = Console(highlight=False)
STYLE = Style.from_dict({
    "prompt": "bold", "bottom-toolbar": "noreverse #888888", "mode": f"noreverse bold {ACCENT}", "warning": "noreverse bold #e5484d",
    "selected": f"bold {ACCENT}", "dim": "#888888",
    "completion-menu": "bg:default", "completion-menu.completion": "bg:default #888888",
    "completion-menu.completion.current": f"noreverse bg:default bold {ACCENT}",
    "completion-menu.meta.completion": "bg:default #888888",
    "completion-menu.meta.completion.current": f"noreverse bg:default {ACCENT}",
})


def say(text, style="dim"):
    console.print(Text(clean(text), style=style))


def short(path):
    path = str(path)
    return "~" + path[len(str(tools.HOME)):] if path.startswith(str(tools.HOME)) else path


# ---------- Menus and permissions ----------

NEW_LINE = "option+enter" if tools.MAC else "alt+enter"
# Enter with shift, alt or command, in the terminals that tell it apart.
ANSI_SEQUENCES.update({seq: Keys.ControlJ for n in (2, 3, 4, 9) for seq in (f"\x1b[13;{n}u", f"\x1b[27;{n};13~")})


def modifier_held():
    """Whether option, shift or command is down. Most Mac terminals send the same thing for enter and option+enter: the system knows."""
    if not tools.MAC:
        return False
    try:
        system = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        system.CGEventSourceFlagsState.restype, system.CGEventSourceFlagsState.argtypes = ctypes.c_uint64, [ctypes.c_int32]
        return bool(system.CGEventSourceFlagsState(0) & 0x1A0000)
    except (OSError, AttributeError):
        return False


def menu(options, start=0):
    """Arrow-key menu. Returns the index, or None with Esc or Ctrl-C."""
    # Someone who is typing must not answer by accident: keys only count after a second without any.
    state = {"i": start, "busy": time.time() if time.time() - draft.last < 3 else 0}
    kb = KeyBindings()

    @Condition
    def busy():
        return time.time() - state["busy"] < 1

    def ignore(e):
        state["busy"] = time.time()
    for key in ("enter", *"123456789"):
        kb.add(key, filter=busy, eager=True)(ignore)
    kb.add("<any>", filter=busy)(ignore)  # not eager: the answers of the terminal itself must get through

    @kb.add("up")
    def _(e):
        state["i"] = (state["i"] - 1) % len(options)

    @kb.add("down")
    def _(e):
        state["i"] = (state["i"] + 1) % len(options)

    @kb.add("enter")
    def _(e):
        e.app.exit(result=state["i"])

    @kb.add("escape", eager=True)
    @kb.add("c-c")
    @kb.add("c-d")
    def _(e):
        e.app.exit(result=None)

    for n in range(min(len(options), 9)):
        @kb.add(str(n + 1))
        def _(e, n=n):
            e.app.exit(result=n)

    def render():
        return FormattedText([("class:selected" if i == state["i"] else "",
                               f" {'❯' if i == state['i'] else ' '} {i + 1}. {clean(o)}\n")
                              for i, o in enumerate(options)])

    termios.tcflush(sys.stdin, termios.TCIFLUSH)  # keys typed earlier must not answer for the user
    return Application(layout=Layout(Window(FormattedTextControl(render, show_cursor=False), height=len(options),
                                            wrap_lines=False)),
                       key_bindings=kb, style=STYLE, erase_when_done=True).run()


def diff_view(lines):
    out, old, new = Text(), 0, 0
    for l in lines:
        l = clean(l)
        if m := re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", l):
            old, new = int(m[1]), int(m[2])
            if out:
                out.append("      …\n", "dim")
            continue
        if l.startswith("+"):
            out.append(f"{new:>5} + {l[1:]}\n", "green")
            new += 1
        elif l.startswith("-"):
            out.append(f"{old:>5} - {l[1:]}\n", "red")
            old += 1
        else:
            out.append(f"{new:>5}   {l[1:]}\n", "dim")
            old, new = old + 1, new + 1
    out.rstrip()
    return out


def ask(kind, title, body, question, always=None, risky=False):
    content = diff_view(body) if kind == "diff" else Text(clean(body))
    parts = [content]
    if risky:
        parts.append(Text("\nWarning: " + (risky if isinstance(risky, str) else "this command may delete or overwrite data. No backup is made."), "bold red"))
    console.print(Panel(Group(*parts), title=Text(clean(title).replace(str(tools.HOME), "~"), "bold"), title_align="left",
                        border_style="red" if risky else ACCENT))
    say(question, "bold")
    choices = [("yes", "Yes")] + ([("always", always)] if always else []) + \
              [("no", "No, and tell Luna what to do differently (esc)")]
    # With a message being written, Enter was probably meant for it: it must not mean yes.
    i = menu([c[1] for c in choices], start=len(choices) - 1 if risky or draft.text.strip() else 0)
    answer = choices[i][0] if i is not None else "no"
    say(f"  ⎿  {'Rejected' if answer == 'no' else 'Approved'}")
    return answer


# ---------- Output ----------

def split_blocks(text):
    """Separates finished Markdown blocks from the one being written."""
    pos, cut, fence = 0, 0, None
    for line in text.splitlines(keepends=True):
        s = line.strip()
        pos += len(line)
        if m := re.match(r"(`{3,}|~{3,})", s):
            if fence is None:
                fence = m[1]
            elif s.startswith(fence) and not s.strip(fence[0]):
                fence = None
        elif not s and fence is None and line.endswith("\n"):
            cut = pos
    return text[:cut], text[cut:]


class LeftHeading(Heading):
    def __rich_console__(self, cons, options):
        self.text.justify = "left"
        self.text.stylize("bold")
        yield self.text


class LeftMarkdown(Markdown):
    elements = {**Markdown.elements, "heading_open": LeftHeading}


def markdown(text):
    md = LeftMarkdown(clean(text), code_theme="ansi_dark", hyperlinks=False)
    for token in md.parsed:  # keep the line breaks written by the model
        for child in token.children or []:
            if child.type == "softbreak":
                child.type = "hardbreak"
    return md


def bullet(content, style="white"):
    t = Table.grid(padding=(0, 1))
    t.add_column(width=1)
    t.add_column(ratio=1)
    t.add_row(Text("⏺", style), content)
    return t


class Resized(LiveRender):
    """When the window gets narrower, the terminal folds the lines already shown: they take more rows, all to be erased."""
    widths = ()

    def __rich_console__(self, cons, options):
        lines = [[]]
        for segment in super().__rich_console__(cons, options):
            if segment.text == "\n":
                lines.append([])
            else:
                lines[-1].append(segment)
        for i, line in enumerate(lines):
            text = "".join(s.text for s in line if not s.control)
            extra = len(text) - len(text.rstrip())  # spaces at the end would be folded too
            while extra and line:
                last = line.pop()
                kept = last.text[:-extra] if extra < len(last.text) else ""
                extra -= len(last.text) - len(kept)
                if kept:
                    line.append(Segment(kept, last.style))
            yield from line
            if i < len(lines) - 1:
                yield Segment.line()
        self.widths = [sum(s.cell_length for s in line) for line in lines]

    def rows(self):
        return sum(max(1, -(-w // max(1, console.width))) for w in self.widths)

    def position_cursor(self):
        self._shape = self._shape and (self._shape[0], self.rows())
        return super().position_cursor()

    def restore_cursor(self):
        self._shape = self._shape and (self._shape[0], self.rows())
        return super().restore_cursor()


class Redraw(Live):
    def __init__(self, *args, **options):
        super().__init__(*args, **options)
        self._live_render = Resized(self.get_renderable(), vertical_overflow=self.vertical_overflow)


class Progress:
    """Animated line: what is going on, for how long, and the text being written."""

    def __init__(self, ag):
        self.ag, self.start, self.tail, self.first, self.label, self.count = ag, time.time(), "", True, None, 0
        self.looked, self.others = 0, 0  # other windows using the model

    def __rich_console__(self, cons, options):
        writing = list(draft.lines(cons, options))
        if self.tail.strip():
            body = markdown(self.tail)
            lines = cons.render_lines(bullet(body) if self.first else Padding(body, (0, 0, 0, 2)), options, pad=False)
            for line in lines[-max(3, cons.height - 7 - len(writing)):]:
                yield Segments(line)
                yield Segment.line()
            yield Text("")
        t = time.time() - self.start
        label = self.label or ("Thinking…" if self.ag.ready.is_set() else "Loading the model into memory…")
        if self.label is None and not self.ag.ready.is_set() and t > 3:
            label += " (can take up to a minute)"
        if not self.count and t > 5:
            if t - self.looked > 2:
                self.looked, self.others = t, core.others_busy()
            if self.others:
                label = "Waiting for another Luna window to finish (the model answers one at a time)"
        info = f" ({t:.0f}s" + (f" · ↓ {self.count} tokens" if self.count else "") + " · esc to interrupt)"
        yield Text.assemble((SPINNER[int(t * 8) % len(SPINNER)] + " " + label, ACCENT), (info, "dim"))
        for line in writing:
            yield Segments(line)
            yield Segment.line()


class Draft:
    """What the user types while Luna works. Enter puts a message in the queue: it is sent when she has finished."""

    TOKEN = re.compile(rb"\x1b\[200~(.*?)\x1b\[201~|\x1b\[(?:13;\d+u|27;\d+;13~)|\x1b[\r\n]|\x1b\[(?!200~)[0-?]*[ -/]*[@-~]|\x1bO.|\x1b[^\[O]|[^\x1b]", re.S)

    def __init__(self):
        self.text, self.queue, self.pending, self.last = "", [], b"", 0.0

    def feed(self, data):
        self.last = time.time()
        data, out, pos = self.pending + data, b"", 0
        while m := self.TOKEN.match(data, pos):
            pos, key = m.end(), m[0]
            if m[1] is not None:
                out += m[1].replace(b"\r\n", b"\n").replace(b"\r", b"\n")  # pasted: its line breaks do not send it
            elif key in (b"\x1b\r", b"\x1b\n") or key.startswith((b"\x1b[13;", b"\x1b[27;")):
                out += b"\n"
            elif key in (b"\r", b"\n"):
                self.add(out)
                out = b""
                if modifier_held():
                    self.text += "\n"
                elif self.text.strip():
                    self.queue.append(self.text.strip())
                    self.text = ""
            elif key in (b"\x7f", b"\x08", b"\x15", b"\x17"):
                self.add(out)
                out = b""
                self.text = "" if key == b"\x15" else re.sub(r"\S*\s*$", "", self.text) if key == b"\x17" else self.text[:-1]
            elif key[0] != 0x1b:
                out += key
        self.pending = data[pos:]
        # A letter can arrive in two pieces.
        for n in range(1, 4):
            if len(out) >= n and out[-n] >= 0xC0 and n < (2 if out[-n] < 0xE0 else 3 if out[-n] < 0xF0 else 4):
                self.pending, out = out[-n:] + self.pending, out[:-n]
                break
        self.add(out)

    def add(self, data):
        self.text += clean(data.decode("utf-8", "ignore").replace("\t", " "))

    def take_back(self):
        """After an interruption, nothing is sent by itself: the queue returns to the input line."""
        self.text, self.queue = "\n".join([*self.queue, self.text]).strip("\n"), []

    def lines(self, cons, options):
        for q in self.queue[-3:]:
            yield from cons.render_lines(Text("  next: " + " ".join(q.split())[:200], "dim", no_wrap=True, overflow="ellipsis"), options, pad=False)
        yield from cons.render_lines(Text.assemble(("> ", "bold"), self.text, ("▌", "dim"), ("" if self.text or self.queue else " you can already type your next message", "dim")),
                                     options, pad=False)[-4:]


draft = Draft()


class Spoken(str):
    """A request that was said, not typed: it is answered out loud."""


@contextlib.contextmanager
def typing():
    """During a whole turn, keys are neither shown by the terminal nor lost, even between two steps."""
    if not sys.stdin.isatty():
        yield
        return
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    tty.setcbreak(fd)
    try:
        yield
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        console.file.write("\x1b[?2004l")
        console.file.flush()


class Keys:
    """While Luna works: Esc interrupts, other keys go to the draft, or are ignored."""

    def __init__(self, on_escape, keep=True):
        self.on_escape, self.keep, self.stop = on_escape, keep, threading.Event()

    def __enter__(self):
        self.fd = sys.stdin.fileno()
        self.saved = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)
        if self.keep:
            console.file.write("\x1b[?2004h")  # the terminal then marks what is pasted
            console.file.flush()
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.thread.start()
        return self

    def watch(self):
        while not self.stop.is_set():
            if select.select([self.fd], [], [], 0.1)[0]:
                data = os.read(self.fd, 4096)
                if not data:
                    return
                if data == b"\x1b" and not draft.pending:
                    self.on_escape()
                elif self.keep:
                    draft.feed(data)

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join()
        termios.tcsetattr(self.fd, termios.TCSADRAIN, self.saved)


@contextlib.contextmanager
def running(stop):
    """Animation while a command runs. Esc stops it."""
    progress = Progress(None)
    progress.label = "Running…"
    with Keys(stop), Redraw(progress, console=console, refresh_per_second=10, transient=True):
        yield


def describe(name, args):
    if not isinstance(args, dict):
        return name
    if name in ("Browser", "Actions"):
        order = ("action", "url", "element", "title", "value", "text", "when")
        main = " ".join(clean(" · ".join(str(args[k]) for k in order if args.get(k))).split())
        return f"{name}({main[:100]}{'…' if len(main) > 100 else ''})"
    main = args.get("operation") or args.get("regime") or args.get("save_as") or args.get("search") or args.get("url") or args.get("page") or " · ".join(filter(None, (args.get("query"), args.get("language")))) or args.get("sql") or args.get("command") or args.get("text") or args.get("path") or args.get("note") or args.get("rules") or ", ".join(map(str, args.get("paths") or []))
    main = " ".join(clean(str(main)).split())
    return f"{name}({main[:100]}{'…' if len(main) > 100 else ''})"


def summary(name, result, ok):
    lines = clean(result).splitlines()
    if not ok:
        return lines[0]
    if name in ("Data", "Accounting", "Tax"):  # the exact figures are always shown, whatever the model says next
        head = lines[1:] if lines[0].startswith("RESULT") else lines
        rows = [l for l in head if not l.startswith(("WARNING", "NOTE computed with"))]
        more = [f"… +{len(rows) - 25} lines"] if len(rows) > 25 else []
        return "\n     ".join(rows[:25] + more + ["⚠ " + l[8:] for l in head if l.startswith("WARNING")])
    if name == "Read" and ": image " in lines[0]:
        return "Read image" + lines[0].rsplit(": image", 1)[1].removesuffix(", attached.")
    if name == "Read" and ": PDF, " in lines[0]:
        shown = sum(l.startswith("--- Page ") for l in lines)
        return f"Read {shown} of {lines[0].rsplit(': PDF, ', 1)[1]}"
    if name == "Read":
        return f"Read {len(lines) - 1} lines"
    if name == "LS":
        return f"Listed {len(lines) - 1} entries"
    if name == "Docs":
        found = [l.split("] ", 1)[1] for l in lines if re.match(r"\[[\w-]+/.*\] ", l)]
        return " · ".join(x[:50] for x in found[:3]) or lines[0][:100]
    if name == "Browser" and len(lines) > 1 and lines[1].startswith("Page: "):
        return lines[1].removeprefix("Page: ")[:90]
    if name == "Browser" and getattr(result, "images", ()):
        return "Looked at the window"
    if name == "Actions":
        return "\n     ".join(lines[:12] + ([f"… +{len(lines) - 12} lines"] if len(lines) > 12 else [])).removeprefix(tools.DONE)
    if name == "Web":
        return f"Found {sum(bool(re.match(r'\d+\. ', l)) for l in lines)} results" if len(lines) > 1 and lines[1].startswith("Results") \
            else lines[1].removeprefix("Page: ")[:90] if len(lines) > 1 else lines[0]
    if name == "Search":
        return result if result == "No results." else f"Found {len(lines)} results"
    if name == "Bash":
        out = lines[1:] or ["(no output)"]
        more = [f"… +{len(out) - 8} lines"] if len(out) > 8 else []
        head = [] if lines[0] == "Exit code 0" else [lines[0]]
        return "\n     ".join(head + out[:8] + more)
    if "SYNTAX ERROR" in result:
        return "Saved, but with a syntax error: " + lines[1].split(": ", 1)[1]
    if name == "PDF":
        return "\n     ".join(l.replace(str(tools.HOME), "~").replace("WARNING", "⚠") for l in lines)
    if name in ("Write", "Edit") and "Previous version" in result:
        return "Updated (previous version kept in backups)"
    return lines[0].replace(str(tools.HOME), "~")


def mentioned(line):
    """Paths written as @path, plus images and PDFs dropped in the terminal (full path, escaped or quoted)."""
    word = r"(?:\\.|[^\\ \t\n])+"
    found = re.findall(rf"(?:^|[ \t\n])@({word})", line)
    for quoted, bare in re.findall(rf"(?:^|[ \t\n])(?:'([^'\n]+)'|((?:/|~/){word}))", line):
        path = quoted or bare
        if Path(path).suffix.lower() in tools.IMAGES | data.FILES | {".pdf", ".txt"}:
            found.append(path)
    for path in dict.fromkeys(found):
        for candidate in (path, re.sub(r"\\(.)", r"\1", path), path.rstrip(".,;:!?)")):
            if (p := Path(os.path.expanduser(candidate))).exists():
                yield p
                break


def attach(line):
    """Adds the content of the files mentioned in a message. Returns (text, images)."""
    extra, images = "", []
    for path in mentioned(line):
        real = path.resolve()
        if not tools.inside(real, [*tools.roots, *tools.readable]):
            tools.readable.add(real)  # named by the user: no need to ask
        kind = "LS" if path.is_dir() else "Data" if data.is_table(path) else "Read"
        try:
            result, ok = tools.call(kind, {"paths": [str(path)]} if kind == "Data" else {"path": str(path)})
        except tools.Rejected as e:
            result, ok = str(e), False
        note = f"  ⎿  {short(path)}: {summary(kind, result, ok)}"
        if console.is_terminal:
            say(note, "dim" if ok else "red")
        elif not ok:
            print(clean(note), file=sys.stderr)
        if ok:
            extra += f"\n\n[Content already attached, no need to open this file again: {path}]\n{result}"
            images += getattr(result, "images", ())
    if extra and console.is_terminal:
        console.print()
    return line + extra, images


class App:
    def __init__(self):
        self.agent = core.Agent()
        self.last_interrupt = 0.0
        self.verify = True
        self.mouth = None  # speaks the current answer, when the request was spoken
        self.talk = None  # the open microphone and the voice
        self.wanted, self.deaf, self.opened = False, "", 0.0
        tools.suspicious = self.suspicious

    # ----- One turn -----

    def interrupt(self):
        self.agent.cancel()
        if self.mouth:
            self.mouth.stop()

    def generate(self, messages, label=None):
        """Streams an answer. Finished blocks are printed for good, the rest stays animated."""
        progress = Progress(self.agent)
        progress.label = label
        text, message = "", None
        # After a calculation, nothing is spoken before its figures are checked: see turn().
        aloud = self.mouth if not data.used(self.agent.messages) else None

        def flush(block):
            if block.strip():
                body = markdown(block)
                console.print(bullet(body) if progress.first else Padding(body, (0, 0, 0, 2)))
                console.print()
                progress.first = False

        with Keys(self.interrupt):
            try:
                with Redraw(progress, console=console, refresh_per_second=10, transient=True):
                    for kind, piece in self.agent.stream(messages):
                        if kind == "done":
                            message = piece
                            break
                        progress.count += 1
                        if kind == "text" and label is None:
                            text += piece
                            if aloud:
                                self.mouth.feed(piece)
                            done, text = split_blocks(text)
                            flush(done)
                            progress.tail = text
            finally:
                progress.tail = ""
                flush(text)
                if aloud:
                    self.mouth.flush()
        return message

    def turn(self, request, images=()):
        ag = self.agent
        ag.cancelled = False
        ag.messages.append(core.message("user", request, images))
        started, edits, fixes, redone = time.time(), len(tools.changes), 0, False
        try:
            for _ in range(core.MAX_STEPS):
                if ag.trim():
                    say("  ⎿  Long conversation: older exchanges were shortened")
                msg = self.generate(ag.messages)
                ag.messages.append(msg)
                if ag.stopped:
                    say(f"  ⎿  Stopped: {ag.stopped}. Rephrase, or type 'continue'.", "red")
                    if not msg.get("tool_calls"):
                        self.check_figures(self.suspicious(msg["content"]))
                        break
                if not msg.get("tool_calls"):
                    if not msg["content"].strip():
                        say("  ⎿  (empty answer, try rephrasing)")
                    unknown = self.suspicious(msg["content"])
                    if unknown and not redone:
                        redone = True
                        say(f"  ⎿  Figures without a calculation ({' · '.join(unknown[:4])}): asking Luna to redo them", "red")
                        console.print()
                        ag.messages.append(core.message("user", data.redo(unknown)))
                        continue
                    if self.mouth and data.used(ag.messages):
                        self.mouth.say(msg["content"])
                    self.check_figures(unknown)
                    report = self.check(tools.changes[edits:], fixes)
                    if not report:
                        break
                    edits, fixes = len(tools.changes), fixes + 1
                    ag.messages.append(core.message("user", report))
                    continue
                for c in msg["tool_calls"]:
                    name, args = c["function"]["name"], c["function"].get("arguments") or {}
                    console.print(Text.assemble(("⏺ ", "green"), (describe(name, args), "bold")))
                    result, ok = tools.call(name, args)
                    say("  ⎿  " + summary(name, result, ok), "dim" if ok else "red")
                    console.print()
                    ag.messages.append(core.message("tool", result, getattr(result, "images", ()), tool_name=name))
            else:
                say(f"Stopped after {core.MAX_STEPS} steps. Type 'continue' to go on.")
            if time.time() - started > 30:
                say(f"✻ Worked for {time.time() - started:.0f}s")
        except tools.Rejected:
            ag.close_turn()
            draft.take_back()
            say("  ⎿  What should Luna do instead?")
        except KeyboardInterrupt:
            ag.close_turn()
            draft.take_back()
            say("  ⎿  Interrupted · What should Luna do instead?", "red")
        except core.ModelError as e:
            ag.close_turn()
            draft.take_back()
            say(f"  ⎿  Model error: {e}", "red")
        self.save()

    def suspicious(self, text):
        """After a calculation, lists the amounts that do not come from it."""
        msgs = [m for m in self.agent.messages if m.get("content") != text and not m.get("content", "").startswith("[Automatic check]")]
        return data.unverified(text, data.sources(msgs)) if data.used(msgs) else []

    def check_figures(self, unknown):
        if unknown:
            say(f"  ⚠ Not found in any calculation or file, check before use: {' · '.join(unknown[:8])}", "bold red")
            if self.mouth:
                self.mouth.tell("unchecked")

    def check(self, edits, fixes):
        """Runs the project's tests after code edits. Returns what the model must fix, or None."""
        files = [p for p, _, _ in edits if p.suffix in verify.CODE and p.exists()]
        found = next(filter(None, map(verify.find, reversed(files))), None) if self.verify else None
        if not found:
            return None
        folder, command = found
        console.print(Text.assemble(("⏺ ", "green"), ("Verify", "bold"), f"({command}) in {short(folder)}"))
        try:
            tools.allow_command(command, folder, f"Run the tests in {folder}", "Run them to check this edit?")
        except tools.Rejected:
            self.verify = False
            say("  ⎿  Automatic tests are off for this session (/verify on to turn them back on)")
            return None
        try:
            code, out = tools.sandboxed(command, folder, timeout=300, write=[folder])
        except tools.Refusal as e:
            say(f"  ⎿  {e}", "red")
            return None
        lines = clean(out).rstrip().splitlines()
        if code == 0:
            say("  ⎿  Tests passed" + (f": {lines[-1][:100]}" if lines else ""), "green")
            self.agent.messages += [core.message("user", "[Automatic check] The tests pass."),
                                    core.message("assistant", "Good.")]
            return None
        if code in (126, 127) or "No module named pytest" in out:
            say("  ⎿  Could not run the tests: " + (lines[-1][:200] if lines else "command not found"), "red")
            say("     Set the right command with /verify <command>")
            return None
        say("  ⎿  Tests failed\n     " + "\n     ".join(lines[-12:]), "red")
        console.print()
        if fixes >= verify.MAX_FIXES:
            say(f"Still failing after {fixes} attempts: stopping here. /undo cancels the edits one by one.", "red")
            self.agent.messages += [core.message("user", "[Automatic check] Failed:\n" + out[-3000:]),
                                    core.message("assistant", "The tests still fail, I am stopping here.")]
            return None
        return (f"[Automatic check] `{command}` in {folder} failed (code {code}).\n{out[-4000:]}\n\n"
                "Fix the code if the failure comes from your change. Do not run the tests yourself: they will run "
                "again automatically after your fix. Do not modify a test just to make it "
                "pass. If it already failed before, or because of the sandbox (no network, no secrets), change nothing "
                "and explain it in one sentence, in the user's language.")

    def save(self):
        try:
            self.agent.save()
        except OSError as e:
            say(f"Could not save the conversation: {e}", "red")

    # ----- Voice -----

    def listen(self, asked=False):
        """Opens the microphone in the background: Luna can be called while the keyboard stays usable. asked: by the user, who wants to know why it fails."""
        def work():
            try:
                if not voice.installed(core.CONFIG["voices"]):
                    raise voice.VoiceError("it is not installed")
                if not voice.alone():
                    raise voice.VoiceError("another Luna window is already listening")
                mouth = voice.Mouth(core.CONFIG["voices"])
                ears = voice.Ears()
                ears.ready.wait()
                if ears.error:
                    raise voice.VoiceError(ears.error)
                if not self.wanted:  # turned off while it was loading
                    return ears.close()
                self.opened = time.time()
                self.talk = voice.Conversation(ears, mouth, str(core.CONFIG["wake_word"]).title())
            except (ImportError, voice.VoiceError, OSError) as e:
                self.wanted = False
                self.deaf = str(e)
                voice.leave()
        self.wanted, self.deaf = True, ""
        if asked:
            with console.status("Waking up the ears and the voice…"):
                work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def stop_listening(self):
        self.wanted, talk, self.talk = False, self.talk, None
        if talk:
            talk.mouth.stop()
            talk.ears.close()
        voice.leave()

    def ear(self):
        """State of the microphone, for the status bar: always visible while it is open."""
        if self.wanted and not self.talk:
            return "voice loading… · "
        if not self.talk:
            return ""
        ears = self.talk.ears
        if ears.error:
            return "🎙 stopped (/voice) · "
        if time.time() - self.opened > 5 and ears.level == 0:
            return "🎙 no sound: allow the microphone · "
        return "🎙 hearing… · " if ears.hearing else "🎙 go ahead · " if time.time() < self.talk.open_until else f'🎙 say "{self.talk.wake}" · '

    def sort(self, heard):
        """What to do with a sentence: returns the request, or None when there is nothing to answer."""
        if heard is None or not self.talk:
            return None
        if voice.is_order(heard, voice.LEAVE):
            return Spoken("/voice off")
        if voice.is_order(heard, voice.STOP):
            return None
        if not heard:
            voice.chime()
            self.talk.stay_open(8)
            return None
        return Spoken(heard)

    @contextlib.contextmanager
    def overhear(self, act):
        """Calls act(sentence) for each sentence meant for Luna, in the background."""
        finished = threading.Event()

        def watch():
            while not finished.is_set():
                if self.talk and not self.talk.ears.error:
                    heard = self.talk.next()
                    if heard is not None and not finished.is_set():
                        act(heard)
                else:
                    time.sleep(0.2)
        thread = threading.Thread(target=watch, daemon=True)
        thread.start()
        try:
            yield
        finally:
            finished.set()
            thread.join(timeout=1)

    def written(self, line):
        """A typed request. "Luna, stop" also interrupts it; another spoken request waits for its turn."""
        def act(heard):
            if voice.is_order(heard, voice.STOP):
                self.interrupt()
            elif request := self.sort(heard):
                draft.queue.append(request)
        with self.overhear(act), typing():
            self.turn(*attach(line))

    def answer(self, request):
        """Answers a spoken request aloud. Calling Luna again interrupts her; the new request comes next."""
        self.mouth = mouth = self.talk.mouth
        normal_ask, normal_mode = tools.ask, tools.mode

        def ask_aloud(*args, **kwargs):
            mouth.tell("permission")
            return normal_ask(*args, **kwargs)

        def act(heard):
            self.interrupt()
            if request := self.sort(heard):
                again.append(request)
        again = []
        tools.ask = ask_aloud
        if tools.mode in ("accept edits", "auto"):
            tools.mode = "manual"  # anyone in the room can talk: edits always need the keyboard
        try:
            mouth.start()
            mouth.lang = voice.language(request, mouth.lang)  # before a short answer such as "Rome."
            self.talk.open_until = 0.0
            with self.overhear(act), typing():
                self.turn(f"{request}{DICTATED}. Current time, reliable: {time.strftime('%H:%M')}. The transcription may "
                          f"contain mistakes. Your answer will be read out loud, in {voice.NAMES[mouth.lang]}: short sentences, "
                          "no list, table or formatting. One to three sentences are enough, unless asked for a story, a recipe "
                          "or details.]")
                progress = Progress(None)
                progress.label = "Speaking…"
                with Keys(mouth.stop), Redraw(progress, console=console, refresh_per_second=10, transient=True):
                    mouth.wait(lambda: bool(draft.queue))
                mouth.stop()
            draft.queue[:0] = again
            if self.talk:
                self.talk.stay_open()
        finally:
            tools.ask, tools.mode, self.mouth = normal_ask, normal_mode if tools.mode == "manual" else tools.mode, None

    # ----- Commands -----

    def read_ahead(self):
        """The model reads the conversation while the user types."""
        self.agent.loading = True
        threading.Thread(target=self.agent.preload, daemon=True).start()

    def command(self, line):
        name = line.split()[0]
        ag = self.agent
        if name in ("/exit", "/quit"):
            raise EOFError
        if name == "/help":
            t = Table.grid(padding=(0, 3))
            for k, v in COMMANDS.items():
                t.add_row(Text(k, ACCENT), v)
            t.add_row("", "")
            for k, v in (("@path", "Attach a file, image or PDF (or drop it in the window)"), ("!command", "Run a shell command yourself"),
                         ("shift+tab", "Switch mode: manual, accept edits, plan, auto"),
                         ("esc", "Interrupt Luna"), (NEW_LINE, "New line"),
                         ("ctrl+c twice", "Quit")):
                t.add_row(Text(k, ACCENT), v)
            console.print(Padding(t, (0, 2)))
        elif name == "/clear":
            self.agent = core.Agent()
            self.read_ahead()
            tools.seen.clear()
            tools.changes.clear()
            tools.readable.clear()
            tools.allowed_commands.clear()
            say("  ⎿  New conversation")
        elif name == "/context":
            used, total = ag.tokens, core.CONFIG["context"]
            filled = min(30, round(30 * used / total))
            console.print(Text.assemble(("  " + "█" * filled, ACCENT), ("░" * (30 - filled), "dim"),
                                        f"  {used:,} / {total:,} tokens ({100 * used // total}%)"))
        elif name == "/memory":
            say(tools.read_notes() or "No saved notes yet.", "")
            say(f"File: {short(tools.NOTES)}")
        elif name == "/add-dir":
            rest = line[len(name):].strip().strip("'\"")
            if not rest:
                return say("\n".join(["Folders Luna can work in:"] + [f"  {short(r)}" for r in tools.roots]
                                     + [f"  {short(r)} (read only)" for r in sorted(tools.readable)]), "")
            path = Path(os.path.expanduser(re.sub(r"\\(.)", r"\1", rest))).resolve()
            if not path.is_dir():
                return say(f"  ⎿  Folder not found: {rest}", "red")
            if tools.is_secret(path):
                return say("  ⎿  This folder holds secrets: not allowed", "red")
            if path not in tools.roots:
                tools.roots.append(path)
                ag.messages += [core.message("user", f"[You can now work in {path} too]"),
                                core.message("assistant", "Understood.")]
            say(f"  ⎿  Luna can now read and write in {short(path)} until you quit")
        elif name == "/voice":
            rest = line[len(name):].strip().lower()
            if rest == "on" or (rest != "off" and not self.wanted):
                if not self.wanted:
                    self.listen(asked=True)
                if self.talk:
                    say(f'  ⎿  Voice on · say "{self.talk.wake}", then your request · "{self.talk.wake.split()[-1]}, stop" to interrupt. You can still type.')
                    say("     Everything stays on this computer, nothing is recorded. Permissions are given on the keyboard.")
                else:
                    say(f"  ⎿  Voice is not available: {self.deaf}", "red")
                    say(f"     To install it, run: {core.tools.BASE}/install.sh")
            else:
                self.stop_listening()
                say("  ⎿  Voice off, the microphone is closed")
        elif name == "/mode":
            rest = line[len(name):].strip()
            if rest not in tools.MODES:
                about = {"manual": "asks before each edit and command", "accept edits": "edits files alone, asks for commands",
                         "plan": "changes nothing, prepares a plan",
                         "auto": "edits and runs commands alone in this folder, asks for risky ones"}
                i = menu([f"{m:<13} {about[m]}" for m in tools.MODES], tools.MODES.index(tools.mode))
                rest = tools.MODES[i] if i is not None else tools.mode
            tools.mode = rest
            say(f"  ⎿  Mode: {tools.mode}")
        elif name == "/undo":
            try:
                path, created = tools.undo()
            except (tools.Refusal, OSError) as e:
                return say(f"  ⎿  {e}", "red")
            what = "removed (it was new)" if created else "restored to its previous version"
            say(f"  ⎿  {short(path)} {what}")
            ag.messages += [core.message("user", f"[I undid your last change to {path}. "
                                                 f"{'The file is deleted' if created else 'The previous version is back'}.]"),
                            core.message("assistant", "Noted.")]
            self.save()
        elif name == "/verify":
            rest = line[len(name):].strip()
            if rest in ("on", "off"):
                self.verify = rest == "on"
            elif rest:
                verify.remember(os.getcwd(), rest)
                self.verify = True
            found = verify.find(Path.cwd() / "x")
            say(f"  ⎿  Automatic tests: {'on' if self.verify else 'off'} · "
                + (f"{found[1]} (in {short(found[0])})" if found else "no tests found here, set them with /verify <command>"))
        elif name == "/web":
            rest = line[len(name):].strip().lower()
            if rest not in ("on", "off"):
                rest = "off" if tools.web else "on"
            if (rest == "on") != tools.web:
                tools.web = rest == "on"
                ag.messages += [core.message("user", core.WEB_ON if tools.web else core.WEB_OFF), core.message("assistant", "Understood.")]
                self.read_ahead()  # the list of tools has changed
            if tools.web and tools.private(ag.messages):
                say("  ⎿  Web search on, but closed in this conversation: it contains files or command outputs. /clear opens a new one.", "red")
            else:
                say("  ⎿  Web search is now ON: your searches are sent to DuckDuckGo. Conversations that contain files stay closed to the web."
                    if tools.web else "  ⎿  Web search is now off")
        elif name == "/alerts":
            rest = line[len(name):].strip().lower()
            core.remember("alerts", rest == "on" if rest in ("on", "off") else not core.CONFIG["alerts"])
            say("  ⎿  Warnings are now shown" if core.CONFIG["alerts"] else
                "  ⎿  Warnings are now hidden, also next time. Measures go on: ask Luna, or type /alerts to show them again")
        elif name in ("/browser", "/actions"):
            what, rest = name[1:], line[len(name):].strip().lower()
            on = rest == "on" if rest in ("on", "off") else not getattr(tools, what)
            if on and what == "actions" and not tools.MAC:
                return say("  ⎿  Actions only exist on a Mac for now.", "red")
            if on and what == "browser" and not browser.installed():
                return say("  ⎿  The browser is not installed yet. Close Luna, then run: luna --setup-browser", "red")
            if on != getattr(tools, what):
                setattr(tools, what, on)
                ag.messages += [core.message("user", core.SWITCHED[what, on]), core.message("assistant", "Understood.")]
                self.read_ahead()  # the list of tools has changed
            if what == "browser" and not on:
                browser.close()
                tools.approved_sites.clear()
            if what == "actions" and not on:
                tools.allowed_actions.clear()
            if on and what == "browser" and tools.private(ag.messages):
                say("  ⎿  Browser on, but closed in this conversation: it contains files or command outputs. /clear opens a new one.", "red")
            else:
                say({("browser", True): "  ⎿  The browser is now ON: a separate window, without your accounts. Luna asks before typing or pressing a button.",
                     ("browser", False): "  ⎿  The browser is now off",
                     ("actions", True): "  ⎿  Actions are now ON: apps, volume, music, reminders, calendar. Luna asks first. macOS also asks, once per app.",
                     ("actions", False): "  ⎿  Actions are now off"}[what, on])
        elif name == "/think":
            core.CONFIG["think"] = not core.CONFIG["think"]
            say(f"  ⎿  Thinking {'on' if core.CONFIG['think'] else 'off'}")
        elif name == "/model":
            names = core.installed_models()
            current = core.CONFIG["model"]
            wanted = line[len(name):].strip()
            if wanted and wanted not in names:
                return say(f"  ⎿  {wanted} is not installed. Installed: {', '.join(names)}", "red")
            i = names.index(wanted) if wanted else menu(names, names.index(current) if current in names else 0)
            if i is not None and names[i] != current:
                core.unload(current)  # two models rarely fit in memory
                core.CONFIG["model"] = names[i]
                tools.vision = core.can_see()
                ag.messages[0] = core.system_message()  # it states the name of the model
                ag.ready.clear()
            say(f"  ⎿  Model: {core.CONFIG['model']} (to keep it, set \"model\" in config.local.json)")
        elif name == "/resume":
            found = ag.sessions()[:9]
            if not found:
                return say("No past conversation in this folder.")
            i = menu([f"{p.stem[:4]}-{p.stem[4:6]}-{p.stem[6:8]} {p.stem[9:11]}:{p.stem[11:13]}  "
                      + " ".join(q.split(DICTATED)[0].split())[:60] for p, q in found])
            if i is not None:
                self.resume(found[i][0])
        elif name == "/compact":
            if len(ag.messages) <= core.HEAD:
                return say("Nothing to compact yet.")
            ag.cancelled = False
            try:
                msg = self.generate(ag.messages + [{"role": "user", "content":
                    "Summarize our conversation so that we can continue it: goal, decisions, files involved, "
                    "what remains to be done. 200 words at most, without any tool, in the language we have been using."}], label="Compacting…")
            except KeyboardInterrupt:
                return say("  ⎿  Interrupted", "red")
            except core.ModelError as e:
                return say(f"  ⎿  Model error: {e}", "red")
            if not msg["content"].strip():
                return say("  ⎿  No summary produced: conversation left unchanged", "red")
            before = tools.private(ag.messages), tools.browsed(ag.messages)
            ag.messages[core.HEAD:] = [{"role": "user", "content": "Summary of our conversation so far:\n" + msg["content"]},
                               {"role": "assistant", "content": "Understood, let's continue."}]
            tools.shortened(ag.messages, before, core.HEAD)
            ag.tokens = ag.size() // 3
            self.save()
            say("  ⎿  Conversation compacted")
        elif name == "/init":
            self.turn("Take a quick look at this folder (list it, then the 2 or 3 most useful files), then create the "
                      "file LUNA.md: what the folder is for, how it is organized, useful commands. 30 lines "
                      "at most, only verified facts, in the main language of the folder's files.")
        else:
            say(f"Unknown command: {name}. Type /help.", "red")

    def resume(self, path):
        self.agent.resume(path)
        self.agent.tokens = self.agent.size() // 3
        for m in self.agent.messages[core.HEAD:][-6:]:
            if m["role"] == "user":
                say("> " + m["content"].split(DICTATED)[0][:500])
            elif m["role"] == "assistant" and m["content"].strip():
                console.print(bullet(markdown(m["content"])))
        say("  ⎿  Conversation resumed")

    def shell(self, command):
        """Command typed by the user: runs directly, and the output joins the conversation."""
        try:
            code, out = tools.run([os.environ.get("SHELL") or "/bin/" + tools.SHELL, "-c", command], visible=True)
        except KeyboardInterrupt:
            return say("  ⎿  Interrupted", "red")
        except tools.Refusal as e:
            return say(f"  ⎿  {e}", "red")
        say("  ⎿  " + "\n     ".join((clean(out).rstrip() or "(no output)").splitlines()), "" if code == 0 else "red")
        self.agent.messages += [
            {"role": "user", "content": f"I ran: {command}\nExit code {code}\n{out[:tools.MAX_OUTPUT]}"},
            {"role": "assistant", "content": "Noted."}]

    # ----- Input -----

    def session(self):
        kb = KeyBindings()

        @kb.add("enter", filter=~completion_is_selected)
        def _(e):
            b = e.current_buffer
            if modifier_held():
                return b.insert_text("\n")
            if b.document.text_before_cursor.endswith("\\"):
                b.delete_before_cursor()
                b.insert_text("\n")
            elif b.text.strip():
                b.validate_and_handle()

        @kb.add("enter", filter=completion_is_selected)
        def _(e):
            b = e.current_buffer
            b.complete_state = None
            if b.text in COMMANDS:
                b.validate_and_handle()

        @kb.add("c-j")
        @kb.add("escape", "enter")
        def _(e):
            e.current_buffer.insert_text("\n")

        @kb.add("s-tab")
        def _(e):
            tools.mode = tools.MODES[(tools.MODES.index(tools.mode) + 1) % len(tools.MODES)]
            e.app.invalidate()

        def toolbar():
            width = console.width
            left = {"manual": "? for shortcuts · manual mode (shift+tab to cycle)",
                    "auto": "⏵⏵ auto mode on · asks only for risky actions (shift+tab to cycle)",
                    "accept edits": "⏵⏵ accept edits on (shift+tab to cycle)",
                    "plan": "⏸ plan mode on (shift+tab to cycle)"}[tools.mode]
            state = "" if self.agent.ready.is_set() else "loading model… · "
            watch = monitor.current
            measures = f"{watch.short()} · " if watch and watch.short() else ""
            room = width - len(state) - len(self.ear()) - len(core.CONFIG["model"]) - 19
            if room < len(left) + len(measures):
                left = left.removeprefix("? for shortcuts · ").replace(" to cycle", "").replace(" · asks only for risky actions", "")
            if room < len(left) + len(measures):
                measures = ""
            right = f"{state}{self.ear()}{measures}{core.CONFIG['model']} · {100 * self.agent.tokens // core.CONFIG['context']}% context"
            gap = " " * max(1, width - len(left) - len(right) - 4)
            return [("", "─" * width + "\n"), ("class:mode" if tools.mode != "manual" else "", "  " + left),
                    ("", gap + right), *[("class:warning", f"\n  ⚠ {w}"[:width]) for w in (watch.active.values() if watch and core.CONFIG["alerts"] else ())]]

        @Condition
        def wants_menu():
            return bool(re.search(r"^/\w*$|(^|\s)@\S*$", ps.default_buffer.document.text_before_cursor))

        # Without cursor position requests, the status bar stays right under the input
        # (prompt_toolkit would hide it, hence the InlineRenderer class).
        output = create_output()
        output.enable_cpr = False
        ps = PromptSession(completer=Complete(), complete_while_typing=wants_menu, output=output, key_bindings=kb, multiline=True,
                             bottom_toolbar=toolbar, style=STYLE, reserve_space_for_menu=16, refresh_interval=0.5,
                             prompt_continuation="  ")
        ps.app.renderer.__class__ = InlineRenderer
        return ps

    def banner(self):
        console.print()
        console.print(logo(console.width))
        console.print()
        say(f"  {core.CONFIG['model']} · runs locally · {short(os.getcwd())}")
        if tools.roots[0] == tools.HOME or tools.roots[0] in tools.HOME.parents:
            say("  Launched from your home folder: Luna can access all of it. Start it in a project to limit it.", ACCENT)
        say("  /help for commands · @ to attach a file · shift+tab to switch mode")
        console.print()

    def warn(self):
        """What the monitor noticed, once, in the conversation. The status bar shows it as long as it lasts."""
        for text in monitor.current.announcements() if monitor.current else ():
            if core.CONFIG["alerts"]:
                say(f"⚠ {text}", "bold red")

    def input(self, session, default):
        """The next request, typed or spoken. Speaking keeps the text being typed for later."""
        app = session.app

        def act(heard):
            request = self.sort(heard)

            def leave():
                if app.is_running and not app.is_done:
                    draft.text = session.default_buffer.text
                    app.erase_when_done = True
                    app.exit(result=request)
            if request and app.loop:
                app.loop.call_soon_threadsafe(leave)
        app.erase_when_done = False
        with self.overhear(act):
            line = session.prompt([("class:prompt", "> ")], default=default)
        if isinstance(line, Spoken):
            say("🎙 " + line, "")
            return line
        return line.strip()

    def loop(self, first=""):
        session = self.session()
        while True:
            if first or draft.queue:
                line, first = first or draft.queue.pop(0), ""
                say(("🎙 " if isinstance(line, Spoken) else "> ") + line, "")
            else:
                try:
                    console.print(Rule(style="dim"))
                    default, draft.text = draft.text.strip("\n"), ""
                    line = self.input(session, default)
                except KeyboardInterrupt:
                    if time.time() - self.last_interrupt < 2:
                        return
                    self.last_interrupt = time.time()
                    say("Press ctrl+c again to exit")
                    continue
                except EOFError:
                    return
            console.print()
            self.warn()
            try:
                if line == "?":
                    self.command("/help")
                elif re.match(r"/[a-z]+(\s|$)", line) and not os.path.exists(line.split()[0]):
                    self.command(line)
                elif line.startswith("!") and not isinstance(line, Spoken):
                    if line[1:].strip():
                        self.shell(line[1:].strip())
                else:
                    self.answer(line) if isinstance(line, Spoken) and self.talk else self.written(line)
            except EOFError:
                return
            except (OSError, ValueError, core.ModelError, core.http.client.HTTPException) as e:
                say(f"  ⎿  {e or type(e).__name__}", "red")
            self.warn()
            console.print()


class InlineRenderer(Renderer):
    height_is_known = True


class Complete(Completer):
    def __init__(self):
        self.files, self.stamp = [], 0.0

    def paths(self):
        if time.time() - self.stamp > 10:
            self.files, end = [], time.time() + 0.3
            for p in tools.walk(os.getcwd()):
                self.files.append(os.path.relpath(p))
                if len(self.files) > 3000 or time.time() > end:
                    break
            self.stamp = time.time()
        return self.files

    def get_completions(self, document, _event):
        text = document.text_before_cursor
        if re.fullmatch(r"/\w*", text):
            for k, v in COMMANDS.items():
                if k.startswith(text):
                    yield Completion(k, -len(text), display_meta=v)
        elif m := re.search(r"(?:^|\s)@(\S*)$", text):
            found = [f for f in self.paths() if m[1].lower() in f.lower() and "\n" not in f]
            for f in sorted(found, key=len)[:20]:
                yield Completion(re.sub(r"([\s\\])", r"\\\1", f), -len(m[1]), display=f)


def headless(request):
    """One answer on standard output, without asking anything: what needs a permission is refused."""
    ag, redone = core.Agent(), False
    tools.history = lambda: ag.messages
    ag.preload()  # the instructions, read alone, are kept by Ollama for the next calls: 1 s instead of 45
    ag.messages.append(core.message("user", *attach(request)))
    for _ in range(core.MAX_STEPS):
        ag.trim()
        hold = data.used(ag.messages)  # figures are checked before being printed
        for kind, piece in ag.stream(ag.messages):
            if kind == "text" and not hold:
                print(clean(piece), end="", flush=True)
        if piece["content"] and not hold:
            print()
        if ag.stopped:
            print(f"Stopped: {ag.stopped}.", file=sys.stderr)
            if not piece.get("tool_calls"):
                if hold:
                    print(clean(piece["content"]))
                    print("WARNING: the figures of this answer were not checked.", file=sys.stderr)
                return 1
        if not piece.get("tool_calls"):
            unknown = data.unverified(piece["content"], data.sources(
                m for m in ag.messages if not m["content"].startswith("[Automatic check]"))) if hold else []
            if unknown and not redone:
                redone = True
                print(f"Figures without a calculation, asking again: {' · '.join(unknown)}", file=sys.stderr)
                ag.messages += [piece, core.message("user", data.redo(unknown))]
                continue
            if hold:
                print(clean(piece["content"]))
            if unknown:
                print(f"WARNING: not found in any calculation or file: {' · '.join(unknown)}", file=sys.stderr)
            return 0
        if hold and piece["content"]:
            print(clean(piece["content"]), file=sys.stderr)
        ag.messages.append(piece)
        for c in piece["tool_calls"]:
            name, args = c["function"]["name"], c["function"].get("arguments") or {}
            print(f"⏺ {describe(name, args)}", file=sys.stderr)
            try:
                result, _ = tools.call(name, args)
            except tools.Rejected:
                result = ("ERROR: edits and commands are not allowed in one-shot mode (luna -p). "
                          "Tell the user to open Luna without -p to do this.")
            if name in ("Data", "Accounting", "Tax"):
                print("  " + summary(name, result, True), file=sys.stderr)
            ag.messages.append(core.message("tool", result, getattr(result, "images", ()), tool_name=name))
    return 1


def has_piped_input(with_question):
    """With a question, only reads real pipes and files: otherwise Luna could wait forever."""
    if sys.stdin.isatty():
        return False
    mode = os.fstat(sys.stdin.fileno()).st_mode
    return not with_question or stat.S_ISFIFO(mode) or stat.S_ISREG(mode)


def main():
    p = argparse.ArgumentParser(prog="luna", description="Local personal assistant.")
    p.add_argument("prompt", nargs="*", help="first message")
    p.add_argument("-p", "--print", action="store_true", help="print one answer and exit")
    p.add_argument("-c", "--continue", dest="resume", action="store_true",
                   help="continue the last conversation from this folder")
    p.add_argument("-r", "--resume", dest="pick", action="store_true",
                   help="choose a past conversation from this folder")
    p.add_argument("--add-dir", action="append", default=[], metavar="FOLDER",
                   help="another folder Luna can work in (can be repeated)")
    p.add_argument("--voice", action="store_true", help="turn the voice on, even if the settings turn it off")
    p.add_argument("--setup-voice", action="store_true", help="download the voice models (once)")
    p.add_argument("--setup-docs", nargs="*", metavar="LANGUAGE", help="index the offline programming documentation")
    p.add_argument("--update-docs", nargs="*", metavar="LANGUAGE", help="download the latest programming documentation")
    p.add_argument("--setup-browser", action="store_true", help="download the separate browser (once)")
    p.add_argument("--web", action="store_true", help="turn web search on")
    p.add_argument("--browser", action="store_true", help="turn the separate browser on")
    p.add_argument("--actions", action="store_true", help="turn actions on this Mac on")
    p.add_argument("--mode", choices=["manual", "accept-edits", "plan", "auto"], default="manual",
                   help="what Luna may do without asking (default: manual)")
    args = p.parse_args()
    tools.mode = args.mode.replace("-", " ")
    for folder in args.add_dir:
        path = Path(folder).expanduser().resolve()
        if not path.is_dir() or tools.is_secret(path):
            sys.exit(f"luna: cannot use this folder: {folder}")
        tools.roots.append(path)
    if args.setup_docs is not None or args.update_docs is not None:
        try:
            return library.setup(args.setup_docs or args.update_docs or (), update=args.update_docs is not None)
        except library.LibraryError as e:
            sys.exit(f"luna: {e}")
    if args.setup_browser:
        try:
            return browser.setup()
        except browser.BrowserError as e:
            sys.exit(f"luna: {e}")
    if args.setup_voice:
        core.load_config()
        try:
            return voice.setup(core.CONFIG["voices"])
        except voice.VoiceError as e:
            sys.exit(f"luna: {e}")
        except ImportError:
            sys.exit("luna: the voice packages are missing. Run install.sh again")
    request = " ".join(args.prompt)
    if has_piped_input(bool(request)):
        piped = sys.stdin.read().strip()
        if piped:  # next to a question, it is a content like an attached file: it closes the web
            request = f"{request}\n\n[Content already attached: standard input]\n{piped}" if request else piped
    interactive = sys.stdin.isatty() and sys.stdout.isatty() and not args.print
    if not interactive and not request:
        sys.exit("luna: no question given.")
    try:
        core.load_config()
        tools.web = tools.web or args.web
        tools.browser = tools.browser or args.browser
        tools.actions = tools.actions or args.actions and tools.MAC
        if interactive:
            with console.status("Starting Ollama…"):
                core.start_server()
        else:
            core.start_server()
            sys.exit(headless(request))
    except core.ModelError as e:
        sys.exit(f"luna: {e}")
    except KeyboardInterrupt:
        sys.exit(130)
    except BrokenPipeError:  # luna -p "…" | head
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        sys.exit(0)
    tools.ask = ask
    tools.running = running
    tools.history = lambda: app.agent.messages
    tools.show_command = lambda c: say("  " + c) if len(c) > 100 or "\n" in c else None
    tools.show_diff = lambda lines: console.print(diff_view(lines))
    app = App()
    if core.CONFIG["monitor"] is True:
        monitor.start()
    app.banner()
    if args.resume:
        found = app.agent.sessions()
        app.resume(found[0][0]) if found else say("No past conversation in this folder.")
    elif args.pick:
        app.command("/resume")
    app.read_ahead()
    if args.voice:
        app.command("/voice on")
    elif core.CONFIG["voice"] is True:
        app.listen()
    app.loop(request)
    if app.agent.file:
        say("\nResume this session with: luna --continue")


if __name__ == "__main__":
    main()
