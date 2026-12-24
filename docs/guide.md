# Luna user guide

To install Luna: [README](../README.md#quick-start)

Luna is an assistant that works on your computer. Write (or talk) to her normally, in your language. You do not need to know anything about programming.

## 1. Start

1. Open the **Terminal**. On a Mac: ⌘ + Space, type `Terminal`, then Enter. On Windows: Start menu, type `PowerShell`, then Enter.
2. Go to the folder of your documents: type `cd`, a space, drag the folder into the window, then Enter.
3. Type `luna`, then Enter.

Luna only works in this folder, so choose a specific one, not your whole computer.

The first start takes up to a minute. After that, she answers much faster. To quit: `/exit`.

## 2. Talk to her

Write your request, then Enter. For example:

- "What's in this folder?"
- "Summarize contract.pdf in 5 points"
- "Write a polite email to remind a client to pay"

To show her a file, **drag it into the window**, or type `@` and choose it.

| To… | Do… |
|---|---|
| write your next message while she works | just type; Enter puts it in the queue, she reads it when she has finished |
| interrupt her | Esc. Your waiting messages come back to the input line |
| start a new line without sending | Option + Enter on a Mac, Alt + Enter on Linux |
| change the subject | `/clear` |
| go back to a past conversation | `/resume` |
| see all the commands | `/help` |

## 3. When she asks for permission

Before changing a file or running a command, Luna shows what she wants to do:

- **Yes**: this time.
- **Yes, allow…** or **don't ask again**: yes, and stop asking for this case.
- **No** (or Esc): tell her what to do instead.

Read before you accept. Accepted too fast? `/undo` cancels her last file edit.

Shift + Tab changes how free she is. Stay in `manual` at first. The `plan` mode is useful for a big request: she prepares a plan without touching anything.

## 4. Accounts

Put your files (FEC, Excel, CSV) in a folder, start Luna there, then ask:

| You want to… | Say for example |
|---|---|
| check a journal | "Audit this FEC" |
| see the result | "Put the income statement and the balance sheet in an Excel file" |
| know who owes you money | "Which customers have not paid?" |
| reconcile the bank | "Reconcile account 512 with bank.csv" |
| question a table | "Total before tax per client in sales.xlsx" |
| study a loan | "Loan of 200,000 over 20 years at 3.5%: what is the monthly payment?" |

The balance sheet, income statement and VAT by month follow the French chart of accounts.

## 5. Taxes, of any country

Luna contains no tax rate, because they change every year. Give her your rules:

> "UK employee, 2026-27: allowance 12,570, then 20% on the first 37,700 of taxable income, 40% above. My salary is 60,000. How much income tax?"

This is an example: check the rules that apply to you. Then:

- "Save this regime as UK employee 2026"
- Later: "With my UK employee 2026 regime, how much for 72,000?"
- On a file: "Apply these rules to each line of payroll.xlsx"

Every currency works.

## 6. Read her results safely

The program calculates to the cent, but Luna can **misunderstand your request**. Three habits:

1. **Look at the table shown above her answer**: it is the real calculation. If it differs from her sentence, trust the table.
2. **Read the formulas** for taxes: is the cap in the right place? Does the rate apply to the right amount?
3. **Never use a figure shown in red or with a warning (⚠)** before checking it.

Luna is neither certified accounting software nor an accountant. Have what you declare checked.

## 7. Create files

- "Put this in an Excel file"
- "Make a PDF report with an introduction and this table"
- "Write this letter in letter.txt"

Files arrive in the folder where you started Luna.

## 8. Talk out loud

Luna listens as soon as she is open: say "**Hey Luna**, what time is it?". She answers out loud, then you have a few seconds to go on without calling her. You can also keep typing: she then answers in writing.

- To interrupt her: "Luna, stop".
- To close the microphone: "Hey Luna, good night", or `/voice`. The same command opens it again.

The 🎙 at the bottom of the window shows that the microphone is open. Nothing is recorded, and nothing leaves your computer.

The first time, on a Mac, let the Terminal use the microphone. Permissions are always given on the keyboard.

## 9. Search the web

It is off at start. Type `/web` to turn it on, and again to turn it off. The words you search then go to the internet.

As soon as a conversation contains one of your files, the web is closed in it: nothing of your documents can leave. To search, open a new conversation with `/clear`.

## 10. Let her use a browser

Some sites need clicks or forms. Type `/browser`: Luna gets a window of her own, separate from your usual browser. Then ask, for example: "Open example.com and find the opening hours".

- The window has **none of your accounts**, and forgets everything when it closes.
- She asks before typing or pressing a button. Read what is shown, then choose.
- She never types a password, a card number or a code. If a site asks for one, or wants to check that you are human, do it yourself in the window, then say "continue". Prefer your own browser for your bank and your accounts.
- As with the web search, the browser is closed in a conversation that contains one of your files: `/clear`.

If Luna says that the browser is not installed, quit, then type `luna --setup-browser`.

## 11. Let her act on your Mac

Type `/actions`, then ask normally:

- "Remind me to buy bread on Saturday at 9"
- "Add a dentist appointment on Monday at 3 pm, for 45 minutes"
- "What do I have in my reminders?"
- "Open Calendar", "Volume at 30", "Pause the music", "Play Nina Simone"

She shows the exact date before adding anything. She cannot read your calendar, nor change or delete anything. The first time, macOS asks whether the Terminal may control the app: accept. This does not exist on Windows and Linux yet.

## 12. Her memory

Say "Remember that I prefer short answers". She will use it next time. `/memory` shows what she noted. Never put a password there.

## 13. Go faster

- Ask for short answers.
- Keep the window open: starting is the slowest moment.
- To chat or write, the light model writes about twice as fast: type `ollama pull qwen3.5:9b` in the Terminal (8 GB, only once), then `/model qwen3.5:9b` in Luna. It makes more mistakes: go back to `/model qwen3.8:27b` for accounts, taxes and code.

## 14. If something goes wrong

| Problem | Solution |
|---|---|
| `luna` is not recognized | Close the window and open a new one |
| "Model not found" or "Ollama is not installed" | Paste the installation line again: it repairs what is missing |
| She is stuck or off topic | Esc, then say it differently. Otherwise `/clear` |
| She refuses to read a file | Its name looks like a secret (password, key…): rename it if it holds none |
| "Waiting for another Luna window" | The model answers one request at a time: let the other window finish, or press Esc in it |
| "Stopped: she was repeating herself" | It happens with small models running at home: ask again in other words |
| She is slow | Close heavy applications, and see "Go faster" |
| The web search or the browser is closed | The conversation contains a file: `/clear` |
| "error 403" on a page | This site refuses programs. Try `/browser`, or another site |
| "macOS refuses that the terminal controls this app" | System Settings > Privacy & Security > Automation: allow it for your Terminal |

## 15. Heat and battery

Luna watches your computer by herself. If it gets too hot, if the memory is full or the battery low, a red line tells you what to do. You can also ask: "Is my computer hot?", "How much power did it use today?". To hide the warnings, or show them again: `/alerts`.

## 16. What stays private

Your files and conversations stay on your computer. Only the web search and the browser, if you turn them on, send something: the words you search, and what you let her type on a site. Conversations are saved, unencrypted, in the `memory` folder of Luna: protect your computer session with a password.
