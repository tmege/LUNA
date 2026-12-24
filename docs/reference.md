# Luna reference

Every command, setting and limit. To begin, read the [user guide](guide.md) instead.

- [Starting it](#starting-it)
- [In the conversation](#in-the-conversation)
- [Modes](#modes)
- [Working folder](#working-folder)
- [Voice](#voice)
- [Accounting and calculations](#accounting-and-calculations)
- [Taxes of any country](#taxes-of-any-country)
- [Creating files](#creating-files)
- [Programming documentation](#programming-documentation)
- [Web search](#web-search)
- [Browser](#browser)
- [Actions on the Mac](#actions-on-the-mac)
- [Watching the computer](#watching-the-computer)
- [Automatic checks](#automatic-checks)
- [Limits of the protection](#limits-of-the-protection)

## Starting it

| Command | Effect |
|---|---|
| `luna` | opens a conversation in the current folder |
| `luna "question"` | opens a conversation with this first message |
| `luna --continue` or `-c` | resumes the last conversation of this folder |
| `luna --resume` or `-r` | picks a past conversation of this folder |
| `luna --web`, `--browser`, `--actions` | opens a conversation with web search, the browser or the actions on the Mac turned on |
| `luna --setup-browser` | downloads the separate browser, once |
| `luna -p "question"` | a single answer; edits and commands are refused, unless `--mode` is given |
| `cat f.txt \| luna -p "Summarize"` | same, with standard input. It counts as one of your files: the web stays closed |

## In the conversation

| | |
|---|---|
| `/help` | list of commands |
| `/clear`, `/compact`, `/context` | empty, summarize or measure the conversation |
| `/resume` | resume a past conversation |
| `/model`, `/think` | switch model, turn thinking on |
| `/memory` | see the notes |
| `/undo` | undo Luna's last file edit of this session; repeat to go further back |
| `/web` | turn web search on or off (`/web on` and `/web off` also work) |
| `/browser` | give Luna a separate browser window, or take it back (`on`, `off`) |
| `/actions` | let Luna act on this Mac, or not (`on`, `off`) |
| `/alerts` | hide or show the warnings about heat, memory, processor and battery; kept for the next sessions |
| `/voice` | close or open the microphone |
| `/verify` | automatic tests: `on`, `off`, or the command to use for this folder |
| `/init` | create a `LUNA.md`, instructions for this folder |
| `/exit` | quit |
| `@file` | attach a file; you can also drag an image, a PDF, a CSV or an Excel file into the window |
| `!command` | run a command yourself; its output joins the conversation |
| typing while she works | your text is shown under the animation. Enter puts it in a queue, sent when she has finished. Ctrl+U erases the line |
| Esc | interrupt; the queue returns to the input line, nothing is sent by itself |
| Shift+Tab or `/mode` | switch mode (see below) |
| `/add-dir folder` | let her work in another folder too |
| Option+Enter or Shift+Enter | new line. On Linux: Alt+Enter. On Windows, where the terminal uses Alt+Enter for full screen: end the line with `\`, then Enter. Ctrl+J works everywhere |

## Modes

| Mode | Edit a file | Run a command |
|---|---|---|
| `manual` (at start) | asks | asks |
| `accept edits` | does it | asks |
| `plan` | forbidden | forbidden |
| `auto` | does it | does it, unless it is spotted as risky |

In every mode, she asks before leaving the folder, and secrets stay blocked. To start in a mode: `luna --mode auto`. With `luna -p`, anything that would need permission is refused.

**In `auto` mode**, a command that is not spotted as risky, a script for example, can modify or delete files of the folder, without backup or `/undo`. Use it in a project tracked by Git or on a copy, not on your original accounts.

## Working folder

Luna works in the folder where she is started. Anywhere else, she asks: once, or for the whole session. To let her read and write in another folder: `/add-dir ~/Documents/Accounts`, or `luna --add-dir ~/Documents/Accounts`. A file that you attach with `@` or drag in is read without asking.

Start her in a specific folder: from your home folder, she would have access to everything.

## Voice

The voice is installed with the rest (about 800 MB) and **the microphone is open as soon as Luna starts**. The status bar always says so (🎙). You can still type: a spoken request is answered out loud, a typed one in writing.

- "**Hey Luna**, what time is it?" in one go, or "Hey Luna", a sound, then your request. "Luna" alone does not wake her.
- After a spoken answer, you have 7 seconds to go on without calling her again.
- "**Luna, stop**" interrupts her, and so does Esc.
- "Hey Luna, good night" or `/voice` closes the microphone; `/voice` opens it again.
- What you were typing is kept when you speak. If you call her while she works on a typed request, yours waits for its turn.

**To keep the microphone closed**: add `"voice": false` to `config.local.json`. `/voice` or `luna --voice` then opens it when you want. If several Luna windows are open, only the first one listens.

The first time, macOS asks to let your terminal use the microphone. On Windows, sound goes through WSLg, included in recent versions of WSL.

**Languages.** She understands [25 European languages](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) and speaks with the voice of the language you use. English and French voices are included. To add another, pick one from [the list](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md), write it in `config.local.json`, then run `luna --setup-voice`:

```json
{"voices": {"en": "en_US-ljspeech-medium", "es": "es_ES-davefx-medium"}}
```

The spoken language is detected among English, French, Spanish, German, Italian and Portuguese. Voice commands such as "stop" exist in English and French.

**Privacy.** While the microphone is open, everything said near it is transcribed on your computer, to look for "Hey Luna". The rest is forgotten at once: no sound and no text is saved. Requests made to Luna are kept with the conversation, like a typed message.

**Safety.** Luna does not recognize who is talking. A spoken request is therefore always treated in `manual` mode (or `plan`), and permissions are given on the keyboard. She can still read the files of the working folder out loud.

**Limits.** In French, "Et Luna…" at the start of a sentence does not wake her, but words close to "Hey Luna" can. With the speakers of the computer, interrupting her while she talks is less reliable than with headphones. `wake_word` in `config.local.json` changes the words.

Built with [onnx-asr](https://github.com/istupakov/onnx-asr) and Parakeet v3 (listening), Silero (speech detection) and [Piper](https://github.com/OHF-Voice/piper1-gpl) (speaking).

## Accounting and calculations

Just ask: "What is the total before tax per client in sales.csv?", "Which invoices of invoices.xlsx are not in bank.csv?". You can also drag a CSV or Excel file into the window.

**On a journal.** French accounting software exports the FEC (*fichier des écritures comptables*). Put it in a folder, start `luna` there, then ask: "Check this FEC", "What is my EBE?", "How much VAT for March?", "Who has not paid me?", "Reconcile account 512 with bank.csv", "Put the balance sheet in an Excel file". Other journals work too, in CSV or Excel, if they have a date, an account, and debits and credits.

| Operation | What to know |
|---|---|
| Journal audit | Does not replace the official test tool of the tax administration. In a long file, only the first problems of each kind are shown: ask for an Excel file to get them all |
| Income statement | Usual intermediate balances of the French chart of accounts; check exceptional items, whose definition changed in 2025 |
| Balance sheet | Simplified; needs the opening entries |
| VAT | By date of entry; for services taxed on receipts, check when VAT is due |
| Unpaid invoices | Uses lettering, then references, then the oldest invoice first; age counted from the invoice date |
| Reconciliation | Invoices paid together, and batches such as all the salaries in one transfer, are matched by their total: these are suggestions, to check |
| Linear depreciation | By days, on a 360-day year |
| Late penalties | Uses the rate you give, or the official default one, known for 2026 only; after that she asks you |

**On any table.** The model chooses the calculation; [DuckDB](https://duckdb.org) does it, to the cent. Excel files are read by [Calamine](https://github.com/dimastbk/python-calamine). Both run locally. Your files are never modified.

- **⚠ alerts**: unreadable amounts (left out of the calculation), duplicates, mixed units, "Total" lines that would be counted twice. Always read them.
- **Raw result**: shown under `Data(…)` or `Accounting(…)`. If it differs from the model's sentence, the raw result is right.
- **Figures without a source**: in tests, the model sometimes worked out an amount by itself, and got it wrong. Luna detects this and has it redo the calculation, once. If some remain, they are shown in red: do not use them. In voice mode, nothing is read out before this check.

The calculation is exact, but the model can choose the **wrong calculation**: wrong column, missing filter, days counted instead of sales (seen in tests), VAT rounded on the total instead of per invoice. This is not certified accounting software: have your tax returns and balance sheet checked by a professional. Excel formulas are read with their last saved value.

**Large files.** Files up to 100 MB. The accounts of an invented company of 250 people (93,000 lines, 11 MB) take 1 to 3 seconds per operation, before the time the model needs to answer; six years of them (559,000 lines, 68 MB), about 10 seconds and 1.6 GB of memory. The model only sees the first lines of a long result and its total: ask for a file to get everything, up to 300,000 rows.

## Taxes of any country

Describe your regime once: "UK employee, 2026-27: allowance 12,570, then 20% up to 37,700 of taxable income, 40% up to 125,140, 45% above. My salary is 60,000". Then "save this regime", and later "use my UK regime for 72,000", or "apply it to staff.xlsx".

- **No tax rate is included in Luna**: they change every year. She uses yours, or those she reads in a file or on the web (`/web on`). Values that come from her memory are flagged: check them.
- Every formula is shown next to its result. **Read them**: the arithmetic is exact, but the model can misunderstand a rule, such as what a cap applies to.
- Saved regimes are text files in `memory/regimes/`, that you can correct by hand. Update them every year.
- The engine gives the same results as official examples or tables from France, Japan, the United Kingdom and Germany. This says nothing about your own rules: have what you declare checked.
- The journal operations above (income statement, balance sheet, VAT by month) still follow the **French** chart of accounts.

## Creating files

- **CSV and Excel**: "Put the revenue per client in revenue.xlsx". The result goes straight into the file, without being copied by the model. Figures, dates and CSV separators follow the region of your computer. To choose: `"region"` in `config.local.json`, `"us"`, `"uk"` or `"eu"`.
- **PDF**: "Make a PDF report with an introduction and this table". Tables come straight from the calculations; **the text around them is written by the model and must be reviewed** (it once wrote "a third" for 38%).

In `manual` mode, a preview is shown before each file is created, and `/undo` cancels it. A replaced file is first copied into `backups/`. Invoices are not supported: no numbering, legal notices or electronic invoicing.

## Programming documentation

The manuals are in this repository (`manuals/`, 31 MB), and indexed by the installation (350 MB on the disk, no connection needed). Luna looks things up by herself; you can also ask "check the docs".

```sh
luna --setup-docs                # index the manuals of the repository again
luna --update-docs               # download the latest versions from the internet
luna --update-docs python rust   # only these; a wrong name shows the list
```

We measured it on 20 precise questions (versions, options, recent features), with the 27b model: **4 right answers without the documentation, 19 with it**, then 10 of 10 on questions written afterwards. Each question was asked once. An answer takes longer, usually 20 to 60 seconds: she has to read.

- It improves facts, not reasoning: code still has to be read and tested. She can also misread a page.
- The documentation comes from [DevDocs](https://devdocs.io), which republishes official manuals, and from the public repositories of [Go](https://go.dev), [Swift](https://github.com/swiftlang/swift-book) and SAP ([ABAP cheat sheets](https://github.com/SAP-samples/abap-cheat-sheets), [Clean ABAP](https://github.com/SAP/styleguides)). Each one belongs to its authors and [keeps its own license](../manuals/LICENSES.md), which is not the one of Luna.
- Commercial books and the rest of the SAP documentation are not included: they are not free.

## Web search

Off at start. Type `/web` in a conversation, or run `luna --web`. To keep it on, add `"web": true` to `config.local.json`.

- **What leaves your computer**: the words searched, sent to [DuckDuckGo](https://duckduckgo.com), and the addresses of the pages read, sent to their sites. Luna introduces herself to sites as "Luna".
- **Your files stay closed to it**: as soon as a conversation contains a file, a folder, a calculation or a command output, the web is closed for that conversation. `/clear` starts a new one. Your saved notes, `LUNA.md` and the name of the working folder are still known to Luna: do not put anything confidential in them if you use the web.
- **Pages are not trusted**: a page can contain false information, or text written to manipulate an assistant. Once a page is read, Luna asks before any edit, command or new note, whatever the mode.
- **No local network**: only public internet addresses, on the usual ports. Your router, printer or connected devices cannot be reached.
- **Limits**: some sites refuse programs, or need JavaScript or an account. PDF files on the web are not read. Search results come from DuckDuckGo, which may refuse too many searches in a short time.

## Browser

Off at start. Type `/browser` in a conversation, or run `luna --browser`. To keep it on, add `"browser": true` to `config.local.json`. For sites that need clicks, forms or JavaScript; to search or read, `/web` is faster.

She can open an address, read the page, follow links, press buttons, fill in fields, choose in lists, tick boxes, go back, and look at the window as an image (slower).

- **Separate window**: a Chromium that starts empty. None of your accounts, cookies or history; nothing is kept once it is closed. It is visible, so you can follow, and act in it yourself.
- **What is asked**: typing, and pressing buttons. You can allow a site until the window is closed. Sending, ordering, publishing and deleting are still asked each time, with the content of the form. So is everything, links included, once a page with a password field was seen. Reading and following links are not asked.
- **What she never does**: type a password, a payment card, a bank account or a one-time code; send a file; download. You can do the first ones yourself in the window.
- **Your files stay closed to it**: same rule as for the [web search](#web-search).
- **No local network**: all the traffic of the window goes through a filter in Luna, which only lets public addresses through, on the usual ports.
- **Pages are not trusted**: only visible text is read. What is approved is checked again just before acting: if the page changed in the meantime, nothing is done.
- **Limits**: buttons that send or order are recognized by the type of form and by words in English, French, Spanish, Portuguese, German and Italian. A dishonest site can give a button a misleading name. Some sites block automated browsers. Do not sign in to important accounts in this window. In `plan` mode she only reads; with `luna -p`, whatever needs a permission is refused.

## Actions on the Mac

Off at start, and on a Mac only. Type `/actions` in a conversation, or run `luna --actions`. To keep them on, add `"actions": true` to `config.local.json`.

| Action | Permission |
|---|---|
| open an installed app | asked; can be allowed for the session |
| set the volume, mute | asked; can be allowed for the session. Knowing the volume is not asked |
| music: play, pause, next, previous; find a title, artist or album in the Music library | asked; can be allowed for the session. Knowing the current song is not asked. Spotify, if open: without the search |
| add a reminder: title, date, notes, list | asked each time |
| add a calendar event: title, date, length, place, notes, calendar | asked each time |
| read the reminders that are not done | asked each time; closes the web and the browser for the conversation |

- In `auto` mode, the actions that can be allowed for the session are not asked, unless a web page was read.
- She cannot read the calendar, nor change or delete a reminder or an event.
- Each action is a fixed script of Luna: what the model writes is only passed as text, never run.
- macOS asks once per app whether the terminal may control it. To change your answer: System Settings > Privacy & Security > Automation.

## Watching the computer

While Luna is open, she measures the computer by herself every 10 seconds: heat of the chip, processor, graphics, memory, power, battery. The status bar shows the temperature and the power when there is room. Ask her: "Is my computer hot?", "How much did it consume this week?".

A warning appears in red, and disappears when the problem is over:

| Warning | When |
|---|---|
| very hot | the chip reaches 100°C, or macOS itself reports a serious heat |
| memory almost full | macOS reports a critical level; on Linux, 96% used |
| processor at its maximum | 92% or more |
| battery low | 15% or less, unplugged |

- Except for the battery, a problem must last about 30 seconds. A graphics card at 100% is normal while Luna writes: it gives no warning.
- **History**: one line a minute in `memory/monitor/`, one CSV file a month, which Excel can open. It stays on your computer and is never erased: delete it when you like. Nothing is measured while Luna is closed.
- **Not measured everywhere**: the power needs a battery (laptops; on Linux, only when unplugged). On Windows, the temperature of the processor is not available. Graphics cards other than those of Apple and NVIDIA are not read. The power is the one of the whole computer, not of Luna alone.
- **To hide the warnings**: type `/alerts`; the same command shows them again. The choice is kept, and the measures go on.
- **To stop measuring**: add `"monitor": false` to `config.local.json`.

## Automatic checks

After a code change, Luna looks for the project's tests (npm, pytest, unittest, cargo, go, make), asks to run them, then fixes failures, 3 times at most. Python, JSON and shell files also get an immediate syntax check. Tests run without any network, even local: those that need it will fail.

## Limits of the protection

- Secrets are recognized by their **name or location** (`.env`, `.ssh`, `*.pem`, "password"…). A password in a file with an ordinary name is not detected.
- Luna's commands run in isolation, with the macOS sandbox, or bubblewrap on Linux and Windows: no network, no secrets, no reading in the rest of your home folder (except installed programs), no clipboard, no screenshot, no microphone or camera, and writing only in the working folder, temporary files and the caches of development tools. In that folder, they can modify or delete without a backup. If the isolation does not work on a system, Luna refuses to run commands.
- Commands that you run with `!` are not sandboxed.
- Luna can commit, but not create a repository, nor change the Git settings or hooks: they could run programs later, outside the isolation. Type `!git init` yourself.
- Spotting risky commands is a help, not a guarantee. Read a script before you run it yourself: outside Luna, nothing limits it.
- `backups/` keeps every replaced file, and is never emptied: delete its content when you like.
