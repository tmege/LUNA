# Luna

**L**ocal **U**niversal **N**eural **A**ssistant

A personal assistant in your terminal, in the style of Claude Code, that runs entirely on your computer (macOS, Linux, Windows) with [Ollama](https://ollama.com). She reads your files, does calculations, writes documents, runs commands and can talk with you. She answers in the language you use.

Independent project, not affiliated with Anthropic.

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

You do not need to know how to code, nor to check all this yourself: the installer does it, and changes nothing if your computer is not suitable. **[Install Luna](#installation)**, then read the **[user guide](docs/guide.md)**.

## Features

Everything below runs on your computer. Once installed, Luna works without any connection.

**Conversation**
- Answers in the language you use; understands text, images, PDF, code, CSV, Excel and French FEC files (`@file` or drag and drop)
- Resumes past conversations, compacts long ones, keeps notes when you ask, reads the instructions of a folder (`LUNA.md`)
- Single answer for scripts (`luna -p`), standard input, choice of model, optional thinking

**Web search** (off until you turn it on)
- Searches the web and reads pages: news, recipes, weather, prices, versions, documentation; gives its sources
- Closed in any conversation that contains your files, so that nothing of them can leave the computer

**Voice**
- Wakes up at "Luna", understands 25 European languages, answers out loud in yours (English and French voices included)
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

**Control**
- Four modes: `manual`, `accept edits`, `plan`, `auto`
- Limited to the working folder; files that look like secrets are blocked

**Not available**: image creation, electronic invoicing, tax returns, connected devices.

## Installation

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

From a copy of the project (on Windows: `powershell -ExecutionPolicy Bypass -File install.ps1`, with `-Check`, `-NoVoice` or `-NoDocs`):

```sh
./install.sh --check      # only lists what is there and what is missing, changes nothing
./install.sh --no-voice   # without the voice; --no-docs: without the programming documentation
```

What is installed if missing: [Ollama](https://ollama.com) and [uv](https://docs.astral.sh/uv/) everywhere; [Homebrew](https://brew.sh) on the Mac; on Linux, with the package manager, git, Python, certificates, zstd, [bubblewrap](https://github.com/containers/bubblewrap) (which isolates the commands), fonts, PortAudio and pciutils. Then Luna in `~/luna`, her models, and the `luna` command. If needed, one line is added to the settings of your shell, and on recent Ubuntu, a security profile that lets bubblewrap work.

On Windows, Luna runs inside [WSL](https://learn.microsoft.com/windows/wsl/about), the Linux made by Microsoft for Windows, which the installer sets up. With less than 24 GB of memory, it lets Linux use three quarters of it (`.wslconfig`, in your user folder).

</details>

### What was tested

December 2026.

| System | Result |
|---|---|
| macOS, Apple chip, 32 GB | used for the development and all the measurements. The new installer was checked, but not run again from start to finish |
| Ubuntu 24.04, Fedora (ARM, in containers) | complete installation with a very small model, then a question, a calculation, a PDF, the manuals and the isolation. Speech models tried on Ubuntu, with a synthetic voice |
| Debian, openSUSE, Arch, Ubuntu 22.04 (in containers) | detection and installation of the needed system packages only |
| Windows | `install.ps1` run against a simulated Windows only. **Not yet tried on a real Windows computer** |

Not tried outside the Mac: the two recommended models, a graphics card, a microphone, and the AppArmor profile of recent Ubuntu. On Linux and Windows, iPhone photos (HEIC) are not read. Not supported: Macs with an Intel chip, Alpine Linux.

## Starting it

New to Luna? The [user guide](docs/guide.md) goes step by step, with examples. What follows is the complete reference.

| Command | Effect |
|---|---|
| `luna` | opens a conversation in the current folder |
| `luna "question"` | opens a conversation with this first message |
| `luna --continue` or `-c` | resumes the last conversation of this folder |
| `luna --resume` or `-r` | picks a past conversation of this folder |
| `luna --web` | same, with web search on |
| `luna -p "question"` | a single answer; edits and commands are refused, unless `--mode` is given |
| `cat f.txt \| luna -p "Summarize"` | same, with standard input |

## In the conversation

| | |
|---|---|
| `/help` | list of commands |
| `/clear`, `/compact`, `/context` | empty, summarize or measure the conversation |
| `/resume` | resume a past conversation |
| `/model`, `/think` | switch model, turn thinking on |
| `/memory` | see the notes |
| `/undo` | undo Luna's last file edit of this session; repeat to go further back |
| `/web on`, `/web off` | turn web search on or off |
| `/verify` | automatic tests: `on`, `off`, or the command to use for this folder |
| `/init` | create a `LUNA.md`, instructions for this folder |
| `/exit` | quit |
| `@file` | attach a file; you can also drag an image, a PDF, a CSV or an Excel file into the window |
| `!command` | run a command yourself; its output joins the conversation |
| Esc | interrupt |
| Shift+Tab or `/mode` | switch mode (see below) |
| `/add-dir folder` | let her work in another folder too |
| Ctrl+J | new line |

## Voice

The voice is installed with the rest (about 800 MB). Type `/voice` in a conversation, or run `luna --voice`:

- "**Luna**, what time is it?" in one go, or "Luna", a sound, then your request.
- After an answer, you have 7 seconds to go on without saying her name again.
- "**Luna, stop**" interrupts her. "Luna, good night" or Esc leaves voice mode and closes the microphone.

The first time, macOS asks to let your terminal use the microphone. On Windows, sound goes through WSLg, included in recent versions of WSL.

**Languages.** She understands [25 European languages](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) and speaks with the voice of the language you use. English and French voices are included. To add another, pick one from [the list](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md), write it in `config.local.json`, then run `luna --setup-voice`:

```json
{"voices": {"en": "en_US-ljspeech-medium", "es": "es_ES-davefx-medium"}}
```

The spoken language is detected among English, French, Spanish, German, Italian and Portuguese. Voice commands such as "stop" exist in English and French.

**Privacy.** While voice mode is on, everything said near the microphone is transcribed on your computer, to look for "Luna". The rest is forgotten at once: no sound and no text is saved. Requests made to Luna are kept with the conversation, like a typed message.

**Safety.** Luna does not recognize who is talking. Voice mode therefore goes back to `manual`, and permissions are given on the keyboard. She can still read the files of the working folder out loud.

**Limits.** A sentence that starts with "Luna" wakes her, even if you are talking about someone else. With the speakers of the computer, interrupting her while she talks is less reliable than with headphones. `wake_word` in `config.local.json` changes the word.

Built with [onnx-asr](https://github.com/istupakov/onnx-asr) and Parakeet v3 (listening), Silero (speech detection) and [Piper](https://github.com/OHF-Voice/piper1-gpl) (speaking).

## Programming documentation

The manuals are in this repository (`manuals/`, 31 MB), and indexed by the installation (350 MB on the disk, no connection needed). Luna looks things up by herself; you can also ask "check the docs".

```sh
luna --setup-docs                # index the manuals of the repository again
luna --update-docs               # download the latest versions from the internet
luna --update-docs python rust   # only these; a wrong name shows the list
```

We measured it on 20 precise questions (versions, options, recent features), with the 27b model: **4 right answers without the documentation, 19 with it**, then 10 of 10 on questions written afterwards. Each question was asked once. An answer takes longer, usually 20 to 60 seconds: she has to read.

- It improves facts, not reasoning: code still has to be read and tested. She can also misread a page.
- The documentation comes from [DevDocs](https://devdocs.io), which republishes official manuals, and from the public repositories of [Go](https://go.dev), [Swift](https://github.com/swiftlang/swift-book) and SAP ([ABAP cheat sheets](https://github.com/SAP-samples/abap-cheat-sheets), [Clean ABAP](https://github.com/SAP/styleguides)). Each one belongs to its authors and [keeps its own license](manuals/LICENSES.md), which is not the one of Luna.
- Commercial books and the rest of the SAP documentation are not included: they are not free.

## Web search

Off at start. Type `/web on` in a conversation, or run `luna --web`. To keep it on, add `"web": true` to `config.local.json`.

- **What leaves your computer**: the words searched, sent to [DuckDuckGo](https://duckduckgo.com), and the addresses of the pages read, sent to their sites. Luna introduces herself to sites as "Luna".
- **Your files stay closed to it**: as soon as a conversation contains a file, a folder, a calculation or a command output, the web is closed for that conversation. `/clear` starts a new one. Your saved notes, `LUNA.md` and the name of the working folder are still known to Luna: do not put anything confidential in them if you use the web.
- **Pages are not trusted**: a page can contain false information, or text written to manipulate an assistant. Once a page is read, Luna asks before any edit, command or new note, whatever the mode.
- **No local network**: only public internet addresses, on the usual ports. Your router, printer or connected devices cannot be reached.
- **Limits**: some sites refuse programs, or need JavaScript or an account. PDF files on the web are not read. Search results come from DuckDuckGo, which may refuse too many searches in a short time.

## Working folder

Luna works in the folder where she is started. Anywhere else, she asks: once, or for the whole session. To let her read and write in another folder: `/add-dir ~/Documents/Accounts`, or `luna --add-dir ~/Documents/Accounts`. A file that you attach with `@` or drag in is read without asking.

Start her in a specific folder: from your home folder, she would have access to everything.

## Modes

| Mode | Edit a file | Run a command |
|---|---|---|
| `manual` (at start) | asks | asks |
| `accept edits` | does it | asks |
| `plan` | forbidden | forbidden |
| `auto` | does it | does it, unless it is spotted as risky |

In every mode, she asks before leaving the folder, and secrets stay blocked. To start in a mode: `luna --mode auto`. With `luna -p`, anything that would need permission is refused.

**In `auto` mode**, a command that is not spotted as risky, a script for example, can modify or delete files of the folder, without backup or `/undo`. Use it in a project tracked by Git or on a copy, not on your original accounts.

## Automatic checks

After a code change, Luna looks for the project's tests (npm, pytest, unittest, cargo, go, make), asks to run them, then fixes failures, 3 times at most. Python, JSON and shell files also get an immediate syntax check. Tests run without any network, even local: those that need it will fail.

## Accounting and calculations

Just ask: "What is the total before tax per client in sales.csv?", "Which invoices of invoices.xlsx are not in bank.csv?". You can also drag a CSV or Excel file into the window.

**On a journal.** French accounting software exports the FEC (*fichier des écritures comptables*). Put it in a folder, start `luna` there, then ask: "Check this FEC", "What is my EBE?", "How much VAT for March?", "Who has not paid me?", "Reconcile account 512 with bank.csv", "Put the balance sheet in an Excel file". Other journals work too, in CSV or Excel, if they have a date, an account, and debits and credits.

| Operation | What to know |
|---|---|
| Journal audit | Does not replace the official test tool of the tax administration |
| Income statement | Usual intermediate balances of the French chart of accounts; check exceptional items, whose definition changed in 2025 |
| Balance sheet | Simplified; needs the opening entries |
| VAT | By date of entry; for services taxed on receipts, check when VAT is due |
| Unpaid invoices | Uses lettering, then references, then the oldest invoice first; age counted from the invoice date |
| Reconciliation | Groups of invoices paid together are suggestions, to check |
| Linear depreciation | By days, on a 360-day year |
| Late penalties | Uses the rate you give, or the official default one, known for 2026 only; after that she asks you |

**On any table.** The model chooses the calculation; [DuckDB](https://duckdb.org) does it, to the cent. Excel files are read by [Calamine](https://github.com/dimastbk/python-calamine). Both run locally. Your files are never modified.

- **⚠ alerts**: unreadable amounts (left out of the calculation), duplicates, mixed units, "Total" lines that would be counted twice. Always read them.
- **Raw result**: shown under `Data(…)` or `Accounting(…)`. If it differs from the model's sentence, the raw result is right.
- **Figures without a source**: in tests, the model sometimes worked out an amount by itself, and got it wrong. Luna detects this and has it redo the calculation, once. If some remain, they are shown in red: do not use them. In voice mode, nothing is read out before this check.

The calculation is exact, but the model can choose the **wrong calculation**: wrong column, missing filter, days counted instead of sales (seen in tests), VAT rounded on the total instead of per invoice. This is not certified accounting software: have your tax returns and balance sheet checked by a professional. Excel formulas are read with their last saved value.

## Taxes of any country

Describe your regime once: "UK employee, 2026-27: allowance 12,570, then 20% up to 37,700 of taxable income, 40% up to 125,140, 45% above. My salary is 60,000". Then "save this regime", and later "use my UK regime for 72,000", or "apply it to staff.xlsx".

- **No tax rate is included in Luna**: they change every year. She uses yours, or those she reads in a file or on the web (`/web on`). Values that come from her memory are flagged: check them.
- Every formula is shown next to its result. **Read them**: the arithmetic is exact, but the model can misunderstand a rule, such as what a cap applies to.
- Saved regimes are text files in `memory/regimes/`, that you can correct by hand. Update them every year.
- The engine gives the same results as official examples or tables from France, Japan, the United Kingdom and Germany (in the automatic tests). This says nothing about your own rules: have what you declare checked.
- The journal operations above (income statement, balance sheet, VAT by month) still follow the **French** chart of accounts.

## Creating files

- **CSV and Excel**: "Put the revenue per client in revenue.xlsx". The result goes straight into the file, without being copied by the model. Figures, dates and CSV separators follow the region of your computer. To choose: `"region"` in `config.local.json`, `"us"`, `"uk"` or `"eu"`.
- **PDF**: "Make a PDF report with an introduction and this table". Tables come straight from the calculations; **the text around them is written by the model and must be reviewed** (it once wrote "a third" for 38%).

In `manual` mode, a preview is shown before each file is created, and `/undo` cancels it. A replaced file is first copied into `backups/`. Invoices are not supported: no numbering, legal notices or electronic invoicing.

## Limits of the protection

- Secrets are recognized by their **name or location** (`.env`, `.ssh`, `*.pem`, "password"…). A password in a file with an ordinary name is not detected.
- Luna's commands run in isolation, with the macOS sandbox, or bubblewrap on Linux and Windows: no network, no secrets, no reading in the rest of your home folder (except installed programs), no clipboard, and writing only in the working folder, temporary files and the caches of development tools. In that folder, they can modify or delete without a backup. If the isolation does not work on a system, Luna refuses to run commands.
- Commands that you run with `!` are not sandboxed.
- Spotting risky commands is a help, not a guarantee. Read a script before you run it yourself: outside Luna, nothing limits it.
- `backups/` keeps every replaced file, and is never emptied: delete its content when you like.

## Files

| | |
|---|---|
| `main.py`, `agent.py`, `tools.py`, `data.py`, `finance.py`, `tax.py`, `export.py`, `library.py`, `web.py`, `verify.py`, `voice.py` | interface, dialogue with the model, tools and protections, calculations, accounting, taxes, file creation, programming documentation, web search, automatic tests, voice |
| `prompt.md` | the assistant's instructions |
| `config.json` | default settings |
| `config.local.json` | your settings: they take priority and updates keep them |
| `install.sh`, `install.ps1` | installation and update: macOS and Linux, Windows |
| `manuals/`, `assets/` | programming manuals with their licenses, and the Silero speech detector (MIT license) |
| `memory/`, `backups/` | notes, conversations and backups; never versioned |

See also [the user guide](docs/guide.md) and [the local model](docs/model.md).

## Tests

```sh
.venv/bin/python -m unittest
```

The accounting exam asks the model 29 questions on an invented company, and compares each answer with a result computed separately. It takes about 20 minutes:

```sh
.venv/bin/python exam.py
```

`exam_code.py` does the same with 20 programming questions.
