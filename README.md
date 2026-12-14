# Luna

**L**ocal **U**niversal **N**eural **A**ssistant

A personal assistant in your terminal, in the style of Claude Code, that runs entirely on your Mac with [Ollama](https://ollama.com). She reads your files, does calculations, writes documents, runs commands and can talk with you. She answers in the language you use.

Independent project, not affiliated with Anthropic.

## Installation

You need a Mac with an Apple chip (M1 or later), at least 16 GB of memory (32 GB recommended) and 12 to 25 GB of free disk space.

1. Open the **Terminal**: press ⌘ + Space, type `Terminal`, then Enter.
2. Paste this line, then Enter:

```sh
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/tmege/luna/main/install.sh)"
```

3. Let it work. If it asks for a password, it is the one of your Mac, to install [Homebrew](https://brew.sh). Nothing shows while you type it: this is normal. The download takes from a few minutes to several hours, depending on your connection.
4. When you see `luna is installed`, open a **new** Terminal window. Type `cd` and a space, drag the folder you want to work on into the window, press Enter. Then type `luna` and press Enter.

If something is interrupted or fails, paste the same line: the installation resumes. **To update**, paste the same line too.

| Memory of the Mac | Model installed | Download |
|---|---|---|
| 32 GB or more | `qwen3.8:27b` | 18 GB |
| 16 to 31 GB | `qwen3.5:9b`, lighter | 8 GB |

**The light model is for conversation, writing and simple tasks, not for accounting**: in our tests it got 14 of 20 accounting questions right, while the large one got 10 of 10. It sometimes answers in the wrong language. Its memory use was measured (8 to 9 GB), but it has not been tried on an actual 16 GB Mac.

What the script installs: Homebrew, [Ollama](https://ollama.com) and [uv](https://docs.astral.sh/uv/) if they are missing, Luna in `~/luna`, the language and voice models, and the `luna` command. It adds one line to `~/.zshrc` if needed. From a copy of the project, `./install.sh` does the same in place, and `./install.sh --no-voice` leaves the voice out.

**To uninstall**: run `ollama rm` followed by the name of the model, then delete the `~/luna` folder (it also holds your notes and conversations) and `~/.local/bin/luna`.

## Starting it

| Command | Effect |
|---|---|
| `luna` | opens a conversation in the current folder |
| `luna "question"` | opens a conversation with this first message |
| `luna --continue` or `-c` | resumes the last conversation of this folder |
| `luna --resume` or `-r` | picks a past conversation of this folder |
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

The first time, macOS asks to let your terminal use the microphone.

**Languages.** She understands [25 European languages](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) and speaks with the voice of the language you use. English and French voices are included. To add another, pick one from [the list](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md), write it in `config.local.json`, then run `luna --setup-voice`:

```json
{"voices": {"en": "en_US-ljspeech-medium", "es": "es_ES-davefx-medium"}}
```

The spoken language is detected among English, French, Spanish, German, Italian and Portuguese. Voice commands such as "stop" exist in English and French.

**Privacy.** While voice mode is on, everything said near the microphone is transcribed on your Mac, to look for "Luna". The rest is forgotten at once: no sound and no text is saved. Requests made to Luna are kept with the conversation, like a typed message.

**Safety.** Luna does not recognize who is talking. Voice mode therefore goes back to `manual`, and permissions are given on the keyboard. She can still read the files of the working folder out loud.

**Limits.** A sentence that starts with "Luna" wakes her, even if you are talking about someone else. With the speakers of the Mac, interrupting her while she talks is less reliable than with headphones. `wake_word` in `config.local.json` changes the word.

Built with [onnx-asr](https://github.com/istupakov/onnx-asr) and Parakeet v3 (listening), Silero (speech detection) and [Piper](https://github.com/OHF-Voice/piper1-gpl) (speaking).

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

The model chooses the calculation; [DuckDB](https://duckdb.org) does it, to the cent. Excel files are read by [Calamine](https://github.com/dimastbk/python-calamine). Both run locally. Your files are never modified.

- **⚠ alerts**: unreadable amounts (left out of the calculation), duplicates, mixed units, "Total" lines that would be counted twice. Always read them.
- **Raw result**: shown under `Data(…)`. If it differs from the model's sentence, the raw result is right.
- **Figures without a source**: in tests, the model sometimes worked out an amount by itself, and got it wrong. Luna detects this and has it redo the calculation, once. If some remain, they are shown in red: do not use them. In voice mode, nothing is read out before this check.

The calculation is exact, but the model can choose the **wrong calculation**: wrong column, missing filter, days counted instead of sales (seen in tests), VAT rounded on the total instead of per invoice. This is not certified accounting software: have your tax returns and balance sheet checked by a professional. Excel formulas are read with their last saved value.

## Creating files

- **CSV and Excel**: "Put the revenue per client in revenue.xlsx". The result goes straight into the file, without being copied by the model. Figures, dates and CSV separators follow the region of your Mac. To choose: `"region"` in `config.local.json`, `"us"`, `"uk"` or `"eu"`.
- **PDF**: "Make a PDF report with an introduction and this table". Tables come straight from the calculations; **the text around them is written by the model and must be reviewed** (it once wrote "a third" for 38%).

In `manual` mode, a preview is shown before each file is created, and `/undo` cancels it. A replaced file is first copied into `backups/`. Invoices are not supported: no numbering, legal notices or electronic invoicing.

## Limits of the protection

- Secrets are recognized by their **name or location** (`.env`, `.ssh`, `*.pem`, "password"…). A password in a file with an ordinary name is not detected.
- Luna's commands run in the macOS sandbox: no network, no secrets, no reading in the rest of your home folder (except installed programs), no clipboard, and writing only in the working folder, temporary files and the caches of development tools. In that folder, they can modify or delete without a backup.
- Commands that you run with `!` are not sandboxed.
- Spotting risky commands is a help, not a guarantee. Read a script before you run it yourself: outside Luna, nothing limits it.
- `backups/` keeps every replaced file, and is never emptied: delete its content when you like.

## Files

| | |
|---|---|
| `main.py`, `agent.py`, `tools.py`, `data.py`, `export.py`, `verify.py`, `voice.py` | interface, dialogue with the model, tools and protections, calculations, file creation, automatic tests, voice |
| `prompt.md` | the assistant's instructions |
| `config.json` | default settings |
| `config.local.json` | your settings: they take priority and updates keep them |
| `install.sh` | installation and update |
| `memory/`, `backups/` | notes, conversations and backups; never versioned |

See also [the local model](docs/model.md).

## Tests

```sh
.venv/bin/python -m unittest
```
