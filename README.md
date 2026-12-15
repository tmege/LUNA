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

## Documentation

| | |
|---|---|
| [User guide](docs/guide.md) | start here: step by step, with examples |
| [Reference](docs/reference.md) | every command, mode, setting and limit |
| [The local model](docs/model.md) | the AI model: choice, settings, measurements, changing it |
| [Licenses of the manuals](manuals/LICENSES.md) | where the programming manuals come from |

## What was tested

December 2026.

| System | Result |
|---|---|
| macOS, Apple chip, 32 GB | used for the development and all the measurements. The new installer was checked, but not run again from start to finish |
| Ubuntu 24.04, Fedora (ARM, in containers) | complete installation with a very small model, then a question, a calculation, a PDF, the manuals and the isolation. Speech models tried on Ubuntu, with a synthetic voice |
| Debian, openSUSE, Arch, Ubuntu 22.04 (in containers) | detection and installation of the needed system packages only |
| Windows | `install.ps1` run against a simulated Windows only. **Not yet tried on a real Windows computer** |

Not tried outside the Mac: the two recommended models, a graphics card, a microphone, and the AppArmor profile of recent Ubuntu. On Linux and Windows, iPhone photos (HEIC) are not read. Not supported: Macs with an Intel chip, Alpine Linux.

## For developers

| | |
|---|---|
| `src/` | the code: `main.py` (interface), `agent.py` (dialogue with the model), `prompt.md` (instructions of the assistant), `tools.py` (tools and protections), `data.py` (calculations), `finance.py` (accounting), `tax.py` (taxes), `export.py` (Excel, CSV, PDF), `library.py` (programming manuals), `web.py` (web search), `verify.py` (automatic tests), `voice.py` (voice) |
| `tests/` | automatic tests, and exams for the model |
| `docs/` | documentation |
| `manuals/`, `assets/` | programming manuals with their licenses; Silero speech detector (MIT license) |
| `bin/luna` | the `luna` command |
| `install.sh`, `install.ps1` | installation and update: macOS and Linux, Windows |
| `config.json` | default settings; yours go in `config.local.json`, which updates keep |

Created on your computer and never versioned: `.venv/` (Python packages), `memory/` (notes, conversations, tax regimes), `backups/` (replaced files), `library/` and `voices/` (indexed manuals, voices).

```sh
.venv/bin/python -m unittest discover tests   # automatic tests, a few seconds
.venv/bin/python tests/exam.py                # the model answers 29 accounting questions, about 20 minutes
.venv/bin/python tests/exam_code.py           # the same with 20 programming questions
```
