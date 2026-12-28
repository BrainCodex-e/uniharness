# UniHarness

An AI tutor that runs on your computer. It finds out what you already know, draws a road map to your goal, and teaches one step at a time, checking that each step landed.

It works with an AI plan you already have (Claude, ChatGPT or Google), so **no API key is needed**. Local models work too. The app is in English and Hebrew.

## How a lesson goes

1. **Check.** You say what you want to learn. The tutor asks a few questions to find where your understanding ends.
2. **Map.** It draws a road map from what you know to your goal. You approve it or change it.
3. **Learn.** One idea, then one question. Get it wrong, and it finds the step that broke and fixes that first.
4. **Remember.** What you learned and what you missed go into one memory across all your subjects, and come back when it's time to review.

The app enforces the order: whichever AI you use, it can't start teaching before the check and the map.

## Quick start

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then:

```bash
git clone https://github.com/BrainCodex-e/uniharness.git
cd uniharness
uv sync
uv run uniharness          # opens http://localhost:8765
```

A short setup helps you sign in. Then type what you want to learn. Claude Code comes with the app; for ChatGPT, install Codex first (`npm install -g @openai/codex`). Trouble signing in? See the [guide](GUIDE.md#if-sign-in-doesnt-work).

## What it can do

- **Teach from your own files.** Add lecture PDFs, notes or homework. It finds the right page, cites it, and opens it beside the chat.
- **Practise properly.** Answer boxes for every question, a solve panel that checks your working line by line, a code editor with tests, flashcards.
- **Show, not just tell.** Graphs, ray diagrams, a live circuit simulator, and small machines you can play with.
- **Talk.** Speak with the tutor in English, Spanish or Hebrew, have any message read to you, or turn a topic into a two-host podcast. Speech runs on your computer.
- **Show you your memory.** A map of everything you've learned, and a list of your mistakes that takes you back to each question.
- **Get things done.** Homework plans, mock exams, presentations, Moodle sync, and a course built from a job posting.

### Modes

Pick up to four when you start a chat, type a command, or just ask.

| To… | Use |
|---|---|
| Learn something | `/teach` `/drill` `/lecture` `/intuition` `/code` |
| Practise and test yourself | `/practice` `/grill` `/feynman` `/quick` `/flashcards` |
| Handle coursework | `/homework` `/verify` `/stuck` `/exam` `/mock` `/cheatsheet` `/present` |
| Listen and speak | `/talk` `/podcast` `/walk` |
| Get a job | `/career` `/jobprep` |
| Look something up, or see it drawn | `/research` `/anatomy` |

A mode is one Markdown file, so you can [write your own](GUIDE.md#your-own-modes).

### Optional extras

| Extra | Install | Then |
|---|---|---|
| Voice | `uv sync --inexact --extra voice` | click 🎧 **Talk**, then **Download** (0.6 GB; 2 GB more for Hebrew) |
| Search your files by meaning | `uv sync --inexact --extra semantic` | press the button in 📚 Library (135 MB) |
| `/anatomy` drawings | [Node.js](https://nodejs.org) 20.10 or newer | |

## How it works

```mermaid
flowchart TD
    accTitle: UniHarness architecture
    accDescr: The browser and Telegram connect through FastAPI, and the terminal connects directly to the tutor. The tutor uses model backends, study tools, and local files.
    Browser["Web browser"] --> Server["Local FastAPI server"]
    Telegram["Telegram bot (optional)"] --> Server
    Server --> Tutor["Tutor core"]
    CLI["Terminal CLI"] --> Tutor
    Tutor <-->|"Prompts and replies"| Backend["Model backends"]
    Tutor <-->|"Calls and results"| Tools["Study tools"]
    Tutor <-->|"Session and learning context"| Data["Local data and course files"]
    Tools --> Data
```

- **Any agent, same tutor.** The tools are served over MCP, so Claude Code, Codex, Gemini CLI, a local model or an API can each run the lesson. You can switch in the middle of one.
- **Rules in code, not only in the prompt.** The app itself refuses a skipped check, a missing map, or a plan you haven't approved.
- **Memory as a graph.** Facts, concepts, mistakes and lessons are linked. Each message brings back what's relevant, including from other subjects.
- **Answers get checked.** Calculations go through Python, and facts through your files or the web, with sources.
- **The tutor gets tested.** [`evals/`](evals/README.md) scores it on questions with known answers and planted mistakes.

The parts of the code are listed in the [guide](GUIDE.md#how-it-works).

## Your data and safety

- Your chats, files and progress are plain files in `data/` on your computer. What you write in a chat, and the parts of your files it needs, go to the AI you chose. Backup to your own Google Drive is optional. Details: [PRIVACY.md](PRIVACY.md).
- The tutor runs Python code it writes on your computer. It's limited, but it isn't a security sandbox, so don't give it files you don't trust.
- It's for running on your own account, for yourself. Don't host it for others or open it to a network.

## Tests

```bash
uv sync --inexact --extra dev
uv run pytest
```

No login or key needed.

## Credits

The teaching approach is inspired by [LearnHarness](https://github.com/amosblomqvist/learnharness). `/anatomy` uses the [Anatomy](https://github.com/wheresryan22/anatomy) kit (MIT). The Hebrew voices are for **non-commercial use** only. Notices are in [`licenses/`](licenses).

**Everything else is in the [full guide](GUIDE.md).**
