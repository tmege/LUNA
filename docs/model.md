# The local model

Luna uses **Qwen3.8-27B**, published by Qwen (Alibaba) and run by Ollama on your machine. On Macs with less than 32 GB of memory, and on Linux and Windows computers without a graphics card of 24 GB, the installer picks `qwen3.5:9b` instead.

## At a glance

| | |
|---|---|
| Name in Ollama | `qwen3.8:27b` |
| Size | 27 billion parameters, 18 GB on disk |
| License | Apache 2.0 (commercial use allowed) |
| Maximum context of the model | 262,144 tokens |
| Context used by Luna | 32,768 tokens |
| Abilities | text, images, tool calls, thinking |
| Knowledge cutoff | not published |
| Languages | not specified on the model card |

Sources: [Qwen's model card](https://huggingface.co/Qwen/Qwen3.8-27B), [Ollama page](https://ollama.com/library/qwen3.8), consulted on December 14, 2026.

## Images and PDFs

- **Images** (PNG, JPEG, HEIC, WebP, GIF, TIFF, BMP): reduced to 1,280 pixels before reading, about 1,000 tokens and 15 to 20 s. Very small text can become unreadable: crop the image.
- **PDFs with text**: the text is extracted, page by page.
- **Scanned PDFs**: pages are shown to the model as images, 3 at most at a time.
- Password-protected PDFs are not read.
- Everything is processed on your computer. Images that were read are saved with the conversation, in `memory/sessions/`.

The model can misread a digit: check important amounts.

## Why this one

It was chosen for a Mac M2 Pro with 32 GB of memory, shared between the system and the model.

| Model | Size | Verdict |
|---|---|---|
| `qwen3.8:27b` | 18 GB | chosen: recent, calls tools, leaves memory for the rest |
| `qwen3.6:35b` | 23 GB | possible, but older and little margin |
| `qwen4:35b` | 36 GB | too big |

This choice is based on size and announced abilities, not on a quality comparison.

## How it works

1. `luna` checks that Ollama answers on `127.0.0.1:11434`, and starts it otherwise.
2. It sends the instructions (`prompt.md`), then a first exchange with the date, the folder and your notes. Your question continues this exchange, so Ollama has nothing to read again.
3. The model answers, or asks for a tool. Luna asks for your permission if needed, runs it, then sends the result back.
4. This repeats until the answer, with 25 steps at most.

The model never acts directly: `tools.py` applies the safety rules.

## Privacy

- The model runs on your computer. Luna only contacts `127.0.0.1`, unless web search is on.
- When Luna starts Ollama, it turns off its cloud features (`OLLAMA_NO_CLOUD=1`). If you start Ollama another way, this setting does not apply.
- The internet is only used to install, update and download models, and for web search when you turn it on (see the [reference](reference.md#web-search)).
- Conversations are saved on your computer, in `memory/sessions/`, so that you can resume them. They also contain the content of the files that were read. They are neither encrypted nor sent anywhere, and you can delete these files whenever you like.

## Settings

Default values are in `config.json`. To change them, create `config.local.json` with only the keys you want, for example `{"keep_alive": "30m"}`: updates do not touch it.

| Key | Default | Effect |
|---|---|---|
| `model` | `qwen3.8:27b` | Ollama model |
| `context` | `32768` | larger: longer conversations, but more memory |
| `think` | `false` | `true`: the model thinks before answering, slower |
| `keep_alive` | `"2h"` | delay before freeing the memory; `"0"` for right away |
| `command_network` | `false` | `true`: accepted commands can use the network |
| `region` | `"auto"` | figures and dates in created files: `"us"`, `"uk"`, `"eu"` |
| `wake_word` | `"hey luna"` | words that wake it |
| `voice` | `true` | microphone open when Luna starts |
| `monitor` | `true` | measures the heat, load and power of the computer |
| `alerts` | `true` | shows the warnings of these measures; changed by `/alerts` |
| `browser`, `actions` | `false` | separate browser, actions on the Mac |
| `voices` | English and French | voice for each language |

`/think` changes this setting for the current session.

Luna uses the values recommended by Qwen:

| Mode | temperature | top_p | top_k |
|---|---|---|---|
| Without thinking | 0.7 | 0.8 | 20 |
| With thinking | 1.0 | 0.95 | 20 |

Qwen also recommends a `presence_penalty` of 1.5 without thinking. Luna does not apply it: Qwen warns that a high value can mix languages, and it gets in the way of copying a text exactly.

## Measurements

Mac M2 Pro, 32 GB, Ollama 0.40.22, context of 32,768 tokens, December 14, 2026. Only a few runs: these are orders of magnitude.

| Measurement | Result |
|---|---|
| First answer, model not loaded | 10 to 60 s, usually 30 to 55 s |
| First word of an answer, once Luna is open | about 0.7 s |
| Opening, model already loaded | 1 to 6 s |
| Voice: from the end of your sentence to the spoken answer | 2 to 5 s (synthetic voices, in tests) |
| 200-word text, without thinking | 35 to 45 s |
| Writing speed, without thinking | about 9 to 13 tokens/s |
| 2,400-pixel image, reduced to 1,280 | 17 to 24 s, against 58 s without reduction |
| Reading new text | 79 tokens/s |
| Memory used by the model | 18 to 19 GB, entirely on the GPU |

In a conversation, Luna loads the model as soon as it opens, while you type. A counter shows the wait.

## Limits

- **Calculations:** it can state a wrong total as exact (see the [reference](reference.md#accounting-and-calculations)). Check every amount.
- It can be wrong or make things up with confidence: check what matters.
- Without web search, it does not know recent news. With it, it can still misread a page or trust a bad source.
- When the conversation goes over about 70% of the context, Luna shortens then removes the oldest exchanges. `/compact` summarizes them instead. To change the subject, use `/clear`.
- A file can contain text that tries to manipulate the model. This is what confirmations are for: read them.

## Changing the model

```sh
ollama pull NAME         # download
ollama list              # see the installed models
ollama rm qwen3.8:27b    # delete the old one, frees 18 GB
```

Then put `{"model": "NAME"}` in `config.local.json`. The model must have the "tools" label on ollama.com, and fit in about 20 GB on a 32 GB Mac.

## Troubleshooting

| Problem | Solution |
|---|---|
| "Model not found" | run the installer again |
| "Ollama is not responding" | run `ollama serve` and read the error |
| "Stopped: the answer was too long" | an answer is limited to a third of `context` (about 10,900 tokens), so that it cannot go on for ever. Type "continue", or ask for a shorter part |
| Slow first message | normal: the model is being loaded into memory |
| Slow computer | lower `context`, or use a smaller model |
| Free the memory now | `ollama stop qwen3.8:27b` |
| See what is loaded | `ollama ps` |
