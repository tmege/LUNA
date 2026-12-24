<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/luna-dark.svg">
    <img src="docs/readme/luna-light.svg" width="820" alt="Luna, Local Universal Neural Assistant">
  </picture>
</p>

<h3 align="center">Your personal assistant, in your terminal, entirely on your computer.</h3>

<p align="center">
  <img src="docs/readme/local.svg" alt="Runs 100% locally">
  <img src="docs/readme/systems.svg" alt="macOS, Linux, Windows">
  <img src="docs/readme/python.svg" alt="Python 3.13">
  <a href="https://ollama.com"><img src="docs/readme/ollama.svg" alt="Runs with Ollama"></a>
</p>

<p align="center">
  <strong>
  <a href="#quick-start">Quick Start</a> &nbsp;·&nbsp;
  <a href="docs/guide.md">User Guide</a> &nbsp;·&nbsp;
  <a href="docs/reference.md">Reference</a> &nbsp;·&nbsp;
  <a href="#examples">Examples</a> &nbsp;·&nbsp;
  <a href="docs/model.md">The Model</a> &nbsp;·&nbsp;
  <a href="#security">Security</a>
  </strong>
</p>

**Luna** is a personal assistant in the style of Claude Code, for everyone. She reads your files, calculates to the cent, writes documents, runs commands, searches the web, uses a browser and talks with you. She answers in the language you use.

The AI model runs on your own computer with [Ollama](https://ollama.com): no account, no subscription, and your files are not sent anywhere. Whatever can reach the internet or act on your apps is off until you turn it on. The microphone is open when she starts, and always shown: nothing is recorded, and `/voice` closes it.

Independent project, not affiliated with Anthropic or NVIDIA.

## What your computer needs

| | Mac | Windows | Linux |
|---|---|---|---|
| **System** | macOS 14 or later | Windows 10 (version 2004 or later) or 11 | Ubuntu, Debian, Fedora, Arch, openSUSE or similar |
| **Processor** | Apple chip (M1 or later) | 64-bit | 64-bit (x86_64 or ARM) |
| **Memory, minimum** | 16 GB | 16 GB | 16 GB, or a graphics card of 8 GB |
| **For the best model** | 32 GB of memory | graphics card of 24 GB | graphics card of 24 GB |
| **Free disk space** | 15 GB; 25 GB for the best model | 30 GB | 15 GB; 25 GB for the best model |

- **Accounting needs the best model.** The lighter one, installed on the other computers, is for conversation, writing and simple tasks.
- **On Windows and Linux without a graphics card, Luna works but is slow.**
- An internet connection is needed for the installation, then only for web searches. A microphone is needed for the voice only.
- Macs with an Intel chip are not supported. Windows has [not been tried on a real computer yet](#what-was-tested).

You do not need to know how to code, nor to check all this yourself: the installer does it, and changes nothing if your computer is not suitable.

## Quick Start

One line to paste. The installer checks the computer, then installs everything that is missing.

### Mac

1. Open the **Terminal**: press ⌘ + Space, type `Terminal`, then Enter.
2. Paste this line, then Enter:

```sh
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/tmege/luna/main/install.sh)"
```

### Linux

Open a terminal and paste the same line as on the Mac. If `curl` itself is missing, install it first (`sudo apt install curl`).

### Windows

1. Open the Start menu, type `PowerShell`, then Enter.
2. Paste this line, then Enter:

```powershell
irm https://raw.githubusercontent.com/tmege/luna/main/install.ps1 | iex
```

3. If Windows asks to restart, do it, then paste the same line again. You will also be asked to choose a name and a password for Linux.

### Then, on every system

1. **Let it work.** It takes from a few minutes to several hours, depending on your connection. Keep the computer awake and plugged in.
2. If it asks for a password, type it and press Enter. Nothing shows while you type: this is normal.
3. When you see `Luna is installed`, open a **new** terminal window.
4. Go to the folder you want to work on: type `cd` and a space, drag the folder into the window, press Enter. On Windows 11, you can also open the folder, then right-click and choose "Open in Terminal".
5. Type `luna`, press Enter, and talk to her normally.

**If something is interrupted or fails**, paste the same line again: the installation resumes. **To update**, paste the same line too.

| Computer | Model installed | Download |
|---|---|---|
| Mac with 32 GB or more; graphics card of 24 GB | `qwen3.8:27b` | 18 GB |
| The others | `qwen3.5:9b`, lighter | 8 GB |

**The light model is for conversation, writing and simple tasks, not for accounting**: in our tests it got 14 of 20 accounting questions right, while the large one got 10 of 10. It sometimes answers in the wrong language. Its memory use was measured (8 to 9 GB), but it has not been tried on an actual 16 GB Mac. Without a graphics card, on Linux and Windows, answers are slow.

**To uninstall**: run `ollama rm` followed by the name of the model, then delete the `~/luna` folder (it also holds your notes and conversations) and `~/.local/bin/luna`. On Windows, do this in the Ubuntu window, then delete the `Luna` folder in `%LOCALAPPDATA%`.

<details>
<summary><b>Details and options</b></summary>

From a copy of the project (on Windows: `powershell -ExecutionPolicy Bypass -File install.ps1`, with `-Check`, `-NoVoice`, `-NoDocs` or `-NoBrowser`):

```sh
./install.sh --check      # only lists what is there and what is missing, changes nothing
./install.sh --no-voice   # without the voice; --no-docs: without the programming documentation; --no-browser: without the separate browser
```

What is installed if missing: [Ollama](https://ollama.com) and [uv](https://docs.astral.sh/uv/) everywhere; [Homebrew](https://brew.sh) on the Mac; on Linux, with the package manager, git, Python, certificates, zstd, [bubblewrap](https://github.com/containers/bubblewrap) (which isolates the commands), fonts, PortAudio and pciutils. Then Luna in `~/luna`, her models, a separate [Chromium](https://playwright.dev/python/) browser, and the `luna` command. If needed, one line is added to the settings of your shell, and on recent Ubuntu, a security profile that lets bubblewrap work.

On Windows, Luna runs inside [WSL](https://learn.microsoft.com/windows/wsl/about), the Linux made by Microsoft for Windows, which the installer sets up. With less than 24 GB of memory, it lets Linux use three quarters of it (`.wslconfig`, in your user folder).

</details>

## What she can do

| | What it does | At start | Learn more |
| --- | --- | --- | --- |
| **Conversation** | Text, images, PDF, code, Excel. Resumes past conversations, keeps notes. You can type your next message while she works. | on | [Guide](docs/guide.md#2-talk-to-her) |
| **Accounting and finance** | Audit of a journal, balance sheet, VAT, unpaid invoices, bank reconciliation, loans. | on | [Reference](docs/reference.md#accounting-and-calculations) |
| **Taxes** | Any country, any currency, from the rules you give. | on | [Reference](docs/reference.md#taxes-of-any-country) |
| **Files** | Creates Excel, CSV, PDF and text files, with a preview, backups and `/undo`. | on | [Reference](docs/reference.md#creating-files) |
| **Code and commands** | Writes code, runs commands in isolation, runs the tests and fixes failures. | on | [Reference](docs/reference.md#modes) |
| **Programming manuals** | 32 languages and tools, searched offline. | on | [Reference](docs/reference.md#programming-documentation) |
| **Web search** | Searches and reads pages, gives her sources. | off: `/web` | [Reference](docs/reference.md#web-search) |
| **Browser** | A separate window, without your accounts, where she clicks and fills in forms. | off: `/browser` | [Reference](docs/reference.md#browser) |
| **Actions on the Mac** | Opens apps, adds reminders and events, sets the volume, plays music. | off: `/actions` | [Reference](docs/reference.md#actions-on-the-mac) |
| **Voice** | Say "Hey Luna", then your request. She answers out loud. You can still type. | on: `/voice` to close the microphone | [Reference](docs/reference.md#voice) |
| **Heat and power** | Watches the temperature, load, memory, power and battery, keeps a history, and warns you when something is too high. | on | [Reference](docs/reference.md#watching-the-computer) |

Not available: full control of the screen and mouse, image creation, electronic invoicing, tax returns, connected devices.

<details>
<summary><b>Every feature in detail</b></summary>

**Conversation**
- Answers in the language you use; understands text, images, PDF, code, CSV, Excel and French FEC files (`@file` or drag and drop)
- Resumes past conversations, compacts long ones, keeps notes when you ask, reads the instructions of a folder (`LUNA.md`)
- Single answer for scripts (`luna -p`), standard input, choice of model, optional thinking

- Shows what you type while she works; Enter puts the message in a queue, sent when she has finished

**Web search** (`/web`)
- Searches the web and reads pages: news, recipes, weather, prices, versions, documentation; gives its sources
- Closed in any conversation that contains your files, so that nothing of them can leave the computer

**Browser** (`/browser`)
- Opens sites that need clicks, forms or JavaScript, in a window that starts empty and keeps nothing
- Reads pages, follows links, fills in fields, chooses in lists, ticks boxes, looks at the window as an image
- Asks before typing or pressing a button; never types a password, a payment card or a code

**Actions on the Mac** (`/actions`)
- Opens an installed app; sets the volume; plays, pauses or skips music, finds a song in the Music library
- Adds a reminder or a calendar event, reads the list of reminders; cannot change or delete any

**Voice**
- Wakes up at "Hey Luna" while you can still type, understands 25 European languages, answers out loud in yours (English and French voices included)
- Can be interrupted; nothing said around her is kept

**Accounting**, computed by the program and not by the model
- Journal audit: FEC columns, balance of each entry, missing numbers, duplicates, dates, accounts, missing documents, suspense accounts, negative cash
- Trial balance, ledger of an account with running balance
- Income statement with the French intermediate balances (margin, value added, EBE, net result), result by month
- Simplified balance sheet with its assets = liabilities check; working capital, payment times, margins and debt ratios
- The whole year in one Excel file: income statement, balance sheet, ratios, months, trial balance
- VAT by month: collected, deductible, to pay
- Unpaid customer and supplier invoices, by name and by age
- Bank reconciliation, and invoices against payments: by reference, by amount and date, by groups

**Finance**
- Loans with insurance and full schedule; linear and declining depreciation (French rules)
- Net present value, internal rate of return, payback; savings; break-even; late payment penalties

**Taxes of any country, in any currency**
- You give the rules of your regime, in your own words: brackets, allowances, caps, charges, VAT or sales taxes, withholding. The program applies them exactly, to one case or to every line of a file (payroll, invoices)
- Regimes can be saved and reused; rounding follows the currency (no decimals for the yen, three for the Kuwaiti dinar)
- A rate that you did not give is flagged

**Calculations and files**
- Any question on CSV and Excel files, to the cent, with alerts on unreadable amounts, duplicates, mixed units and total lines
- Creates CSV, Excel (several sheets) and PDF documents, without the model copying the figures
- Detects figures without a source in an answer, has them redone, or shows them in red

**Programming documentation**, offline
- Official manuals of 32 languages and tools, searched in a few milliseconds without any connection: Python, JavaScript, TypeScript, HTML, CSS, Web APIs, HTTP, Node.js, React, C, C++, Rust (with The Rust Book), Go (with its specification), Java, Kotlin, Swift, PHP, Ruby, Perl, Lua, R, SQL (PostgreSQL, SQLite, DuckDB), Bash, Zsh, COBOL, SAP ABAP, Git, Docker, GNU Make, Sass
- Checked before answering a question on a syntax, an option or a version

**Code and commands**
- Reads, searches, writes and edits files, with a preview before each change; `/undo` and automatic backups
- Runs commands in isolation (macOS sandbox, bubblewrap on Linux and Windows), without network or access to secrets
- Finds and runs the project's tests after a change, then fixes failures

**Watching the computer**
- Measures heat, processor, graphics, memory, power and battery while she is open, without any command
- Simple warning in red when it lasts: too hot, memory full, processor stuck, battery low; `/alerts` hides them
- History on your computer; answers questions such as "how much did it consume this week?"

**Control**
- Four modes: `manual`, `accept edits`, `plan`, `auto`
- Limited to the working folder; files that look like secrets are blocked

</details>

## How it works

![Luna: you talk to her in the terminal; the local model proposes; the program checks, asks you, then acts](docs/readme/how.svg)

1. You write or speak. The model, on your computer, answers or proposes to use a tool.
2. The program checks the request: working folder, secrets, network, risky commands.
3. If something would be changed, sent or run, you see exactly what, and you decide.
4. The program does the work and gives the result back to the model. **Amounts are calculated by the program**, not by the model, and a figure without a source is flagged.

## Examples

| Say… | Luna… |
| --- | --- |
| "Check journal.csv for mistakes" | audits the accounts: balance, duplicates, missing numbers |
| "Net salary for 3,200 gross: 22% charges, capped at 3,000" | writes the rules, applies them and shows each step |
| "Summarize contract.pdf in 5 points" | reads the PDF, even scanned |
| "What's new in Python 3.14?" | looks in the offline manual |
| "Remind me to call Paul on Monday at 9" | shows the reminder, then adds it once you agree (`/actions`) |
| "Find the cheapest travel book on this site" | opens the site in her own window and looks through it (`/browser`) |
| "Turn these invoices into an Excel file by month" | calculates, then creates the file |

The [user guide](docs/guide.md) goes through them step by step.

## Security

| Risk | Protection |
| --- | --- |
| **Your files leave the computer** | Web and browser are off at start, and close in any conversation that contains your files. |
| **A command does damage** | Commands run in isolation, without network or secrets, and only write in the working folder. |
| **A web page manipulates the assistant** | Pages are treated as data. After reading one, she asks before any change, whatever the mode. |
| **The browser acts in your name** | Its window has none of your accounts. Sending, ordering or deleting is asked each time. |
| **The microphone hears everything** | Speech is transcribed on your computer and forgotten at once unless it starts with "Hey Luna". Anyone could speak, so permissions are given on the keyboard only. |
| **Passwords** | Files that look like secrets are never read; passwords, cards and codes are never typed. |

These protections reduce the risks, they do not remove them: read the [limits](docs/reference.md#limits-of-the-protection).

## What was tested

December 2026.

| System | Result |
|---|---|
| macOS, Apple chip, 32 GB | used for the development and all the measurements. The new installer was checked, but not run again from start to finish |
| Ubuntu 24.04, Fedora (ARM, in containers) | complete installation with a very small model, then a question, a calculation, a PDF, the manuals and the isolation. Speech models tried on Ubuntu, with a synthetic voice |
| Debian, openSUSE, Arch, Ubuntu 22.04 (in containers) | detection and installation of the needed system packages only |
| Windows | `install.ps1` run against a simulated Windows only. **Not yet tried on a real Windows computer** |

The browser was tried on a Mac only, on practice sites and against a hostile test site. The actions on the Mac were tried with a simulated Reminders, Calendar and Music; only the volume was read for real. Heat and power were measured on a Mac; the Linux version was only tried with simulated sensors.

**Accounting on a large file.** We invented a company of 250 people: 93,000 accounting lines, payroll, invoices, a bank statement, and mistakes hidden on purpose. The large model was asked 13 questions, once each: revenue, VAT, unpaid invoices, payroll by department, bank reconciliation, audit. All the expected figures, calculated separately, were in its answers. On 29 shorter accounting questions it got 27 right the first time; the two others led to corrections in Luna and were then answered correctly. This is one company, not a guarantee.

Not tried outside the Mac: the browser, the two recommended models, a graphics card, a microphone, and the AppArmor profile of recent Ubuntu. On Linux and Windows, iPhone photos (HEIC) are not read. Not supported: Macs with an Intel chip, Alpine Linux.

## What is in this repository

| Component | What it does |
| --- | --- |
| [`src/`](src/) | The code: `main.py` (interface), `agent.py` (dialogue with the model), `prompt.md` (instructions of the assistant), `tools.py` (tools and protections), `data.py` (calculations), `finance.py` (accounting), `tax.py` (taxes), `export.py` (Excel, CSV, PDF), `library.py` (programming manuals), `web.py` (web search), `browser.py` (browser), `actions.py` (actions on the Mac), `monitor.py` (heat and power), `verify.py` (automatic tests), `voice.py` (voice) |
| [`docs/`](docs/) | Documentation |
| [`manuals/`](manuals/), [`assets/`](assets/) | Programming manuals with their licenses; Silero speech detector (MIT license) |
| [`bin/luna`](bin/luna) | The `luna` command |
| [`install.sh`](install.sh), [`install.ps1`](install.ps1) | Installation and update: macOS and Linux, Windows |
| [`config.json`](config.json) | Default settings; yours go in `config.local.json`, which updates keep |

Created on your computer and never versioned: `.venv/` (Python packages), `memory/` (notes, conversations, tax regimes, measures of the computer), `backups/` (replaced files), `library/` and `voices/` (indexed manuals, voices).

## Documentation

| Topic | Where |
| --- | --- |
| Start here: step by step, with examples | [User guide](docs/guide.md) |
| Every command, mode, setting and limit | [Reference](docs/reference.md) |
| The AI model: choice, settings, measurements, changing it | [The local model](docs/model.md) |
| Where the programming manuals come from | [Licenses of the manuals](manuals/LICENSES.md) |
