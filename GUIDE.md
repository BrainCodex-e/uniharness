# UniHarness guide

Everything the app does, in detail. New here? Start with the [README](README.md).

- [If sign-in doesn't work](#if-sign-in-doesnt-work)
- [📚 Library: see and control your data](#-library-see-and-control-your-data)
- [Modes](#modes)
- [The probe: starting where you are](#the-probe-starting-where-you-are)
- [The plan map](#the-plan-map)
- [Interactive learning (beyond chat)](#interactive-learning-beyond-chat)
- [🎧 Talk: a tutor you can speak with](#-talk-a-tutor-you-can-speak-with)
- [Getting things done: homework, exams, Moodle, phone](#getting-things-done-homework-exams-moodle-phone)
- [Hebrew (RTL)](#hebrew-rtl)
- [Subjects: you decide](#subjects-you-decide)
- [Switching agents mid-conversation](#switching-agents-mid-conversation)
- [Model, effort and context](#model-effort-and-context)
- [Seeing the model think](#seeing-the-model-think)
- [Presentations (`/present`)](#presentations-present)
- [Memory: one graph (graph RAG)](#memory-one-graph-graph-rag)
- [Your own modes](#your-own-modes)
- [How you like to learn](#how-you-like-to-learn)
- [Your data](#your-data)
- [How it works](#how-it-works)
- [Choosing the agent](#choosing-the-agent)
- [Web research](#web-research)
- [Subscription, models & limits](#subscription-models--limits)
- [Notes](#notes)

## If sign-in doesn't work

If the app says Claude Code isn't signed in (this can happen on macOS, where the login lives in the Keychain), make a long-lived token instead:

```bash
claude setup-token                       # prints a token tied to your subscription
export CLAUDE_CODE_OAUTH_TOKEN=...       # Windows: setx CLAUDE_CODE_OAUTH_TOKEN "..."
```

Make sure `ANTHROPIC_API_KEY` is **not** set, because Claude Code would bill that key instead of your plan. UniHarness drops it automatically when it starts.

## 📚 Library: see and control your data

- **Subjects & files:** every subject with its files, sessions and facts. Drag files into the box to add them (or click it to choose), then open, move or delete them; see which ones have been read into memory, and read them in one at a time. Files you attached in a chat are listed too; every session in that subject can search them, whichever agent you use. Memory belongs to the subject: deleting a chat keeps what it taught, and asks whether to keep its files.
- **Sessions:** which agent and model answered, how much each session taught you, and its size. Rename, move or delete them.
- **Memory:** everything in the brain as one list. Search, filter (not tested, shaky, not linked to anything…), then delete or move many at once.
- **Agents:** each agent's type, account, models and status, where it was used, and how much of your Claude or ChatGPT plan is left (the sidebar shows this for the agent you're using; checking is free). Every reply in the chat also shows the agent and model that wrote it.
- **Trash:** deleted things stay restorable until you empty it.

### How the tutor uses your files

It doesn't read everything. For each question it searches page by page and opens only the pages it needs. PDFs over 20 pages that you attach in a chat aren't pasted into the conversation either; they're looked up the same way.

When the tutor mentions a page ("lecture5.pdf p.12"), click it and the page opens next to the chat. **Quiz me on this page** hides it again and asks you about it, so you practise remembering instead of rereading.

- **By words:** always on. Finds exact terms, names and symbols.
- **By meaning:** finds the right page when you use other words or another language (ask in Hebrew, find the English slide). Install with `uv sync --inexact --extra semantic`, then press the button in 📚 Library to download the model once (135 MB). Run the app with `uv run --extra semantic uniharness` to keep the extra installed. It runs on your computer.
- **Memory by meaning:** the same optional model also helps find relevant memories across subjects. It combines word and semantic matches, favors the current subject, then follows existing memory links. New memories may be indexed in the background; word search remains available while indexing or if the model is unavailable. Each memory is embedded once and kept in `data/index/memory_vectors.npz`.
- **Connections between subjects:** with search by meaning on, the tutor also sees pages from your other subjects that are close in meaning, such as filtering an image in optics and filtering noise from EEG. A link starts as a guess. When it matters in a lesson, the tutor reads both pages and saves what is the same and what is different, or removes the link for good. Links follow your files: add one and it can connect right away, delete it and its links go too. Your progress stays separate in each subject. Finding links runs on your computer without AI calls (`uniharness/links.py`); the saved explanations are in `data/brain/links.json`.
- **Picture pages:** slides whose equations are images have almost no text to search. **Describe picture pages** in the Library has your background agent look at each one once and write down what it shows. This uses your plan, so it only runs when you ask, and a page is never read twice: the text is kept in `data/index/described.json`.

In 🧠, the **Light size** and **Glow** sliders control how the 3D view looks.

## Modes

**Choose them before you start.** A new chat shows all modes: pick up to 4, then write your first message (or press **Start**). The first one leads; the tutor brings in the others when they fit. To change them later, click the mode name in the top bar. No message is needed.

| Command | What it's for |
|---|---|
| `/teach <topic>` | Learn something properly: probe → plan → one step + one check at a time |
| `/practice <topic>` | Exam-style problems in your course's style; the answer is verified and locked in *before* you see the problem; hint ladder |
| `/grill <topic>` | Rapid-fire escalating questions with a score. Finds the holes before the exam does |
| `/verify` | Attach your homework (photo/PDF/text): it finds the **first wrong step** instead of handing you the answer |
| `/research <topic>` | Look something up properly: several searches, reads and cross-checks sources, cites them, offers to keep the best in your brain |
| `/stuck` | Socratic hints to get unstuck on a problem without it being done for you |
| `/quick` | 10 minutes, zero decisions: due reviews + quick wins. For days when starting is the hard part |
| `/lecture <file>` | Walk through a specific lecture in your lecturer's notation, then save a summary note |
| `/exam` | Plan backwards from an exam date in short, realistic sessions, saved as a note |
| `/feynman <topic>` | You explain; it plays a curious confused student and pokes holes |
| `/intuition <topic>` | Plots and physical pictures for things you can compute but don't *feel* |
| `/cheatsheet <topic>` | A verified formula sheet in your course's notation |
| `/talk <language, scene>` | Practise a language out loud: the tutor plays the waiter, the clerk, the friend |
| `/podcast <topic or file>` | An audio lesson with two hosts, recorded on your computer |
| `/walk` | A short spoken review for when you can't look at the screen |
| `/drill <topic>` | Teach and grill in one loop |
| `/homework` | Splits an assignment over the days you have, then coaches each problem |
| `/mock` | A timed mock exam in the style of your past exams |
| `/present` | Builds a talk with you, then rehearses it |
| `/code <topic>` | Coding drills that climb from reading code to writing it |
| `/flashcards` | Cards for the few things worth memorising |
| `/career <job posting>` | A job posting becomes a course: its skills in order, then a project you build |
| `/jobprep` | CV, project pitch and mock interviews |
| `/anatomy <idea>` | Draws the idea as a small machine you can play with, while another mode teaches |

Other commands: `/subject <name>`, `/park <thought>`, `/break`, `/normal`, `/done` (saves a summary so next session picks up where you stopped), `/help`.

You don't have to use commands; asking "quiz me on root locus" switches modes by itself.

## The probe: starting where you are

Every lesson starts in a **probe phase**: `/teach`, `/lecture`, `/intuition`, `/code`, and a plain "teach me X" (🔍 badge in the top bar):

1. The goal is made concrete ("understand entropy" → "predict the sign of ΔS for common processes and say why").
2. The brain and learner model are checked first: what you've shown before isn't re-tested, and knowledge from *other* courses counts.
3. A few questions, one at a time, chosen so different mental models give different answers. It asks for your reasoning, not definitions.
4. Binary search for your edge: a strong answer jumps ahead, a miss narrows back.
5. You get a card: ✅ solid / 🟡 partial / ⭕ gap per strand, your floor, your edge, and where teaching starts. Those results go into your learner model.

**Every chat starts this way, with or without a mode.** Name a topic or ask for an explanation and you get the check and then a plan. Quick questions, small talk and given work (homework, a text to fix, slides) are simply answered. If the tutor starts teaching in plain text without a plan, the app sends it back to make one.

It opens with a **start card**: a short intro to the topic, what you could focus on, and how to begin (quick check, or overview first). Each question has a short explanation above it, and once you answer, the card shows whether you were right, the right answer and why. The assessment lists what you got right and wrong. The app enforces this: a question without its explanation is refused.

The rules live in `uniharness/prompts/probe.md`; edit them to change how it measures.

## The course map

A whole subject (a language, a university course, a skill) is more than one lesson. After the opening questions the tutor draws its **course map**: every unit the subject needs, in the order they build on each other. Open it with 🧭 *map* under the subject in the sidebar, or 🧭 *Course map* in the memory map.

- **Units, then steps.** Each unit has its own goal and its own lesson map (below). *Continue* opens it where you stopped, however many sittings it takes.
- **Nothing is locked.** Pick any unit; the tutor says so if it builds on one you haven't finished.
- **Nothing is skipped.** The opening questions decide where you start and how fast. A unit you seem to know gets a quick pass, and is still checked.
- **Every unit ends with a unit check**, and a card shows how well you hold each step. What isn't mastered comes back in reviews. The check also asks one thing from an earlier unit.
- **Sessions open with reviews.** When something from earlier units is due, the tutor offers 2-4 short questions first, at least one without options. Say so if you'd rather go straight on. A miss takes that unit from *mastered* back to *learned*; showing it again brings it back.
- **Later units remember earlier ones.** Finishing a unit saves a short summary, which later lessons get instead of the old chat. Units you've started are in the memory map too.

**How well you know a step** comes from the kinds of answers you gave, not from how many:

| Level | What you showed |
|---|---|
| introduced | it was taught, no right answer yet |
| recognises it | you picked the right option |
| recalls it | you brought it back in an empty box |
| explains it | you put it in your own words |
| mastered | all of these, and you used it: solved a hard problem (engineering, science, maths), said it yourself (a language), or handled a new case (anything else) |

The tutor tells you the level and what it would do next; **you decide when to move on**. Choose what proves mastery for a subject at the bottom of its course map. Picking right options alone never makes a concept "solid", and a wrong answer later takes "mastered" back.

The rules live in `levels.py` and `coursemap.py`, and the teaching loop in `tools/groups.py` ("The plan").

## The plan map

After the probe, the tutor plans (it's told to think hard here) and draws the plan as a **dependency map** in a panel beside the chat (🗺 in the top bar):

- **Nodes are landmarks**, not lesson steps: ◆ foundations (taken as given) at the bottom, the stations in between, ★ your goal on top. An arrow means "needed before". Only what's on the path to your goal is on the map, and what you already know is shown dashed and skipped.
- **You approve it first.** The tutor explains the approach in a few sentences and waits: *✓ Looks good* or *✎ Change something*.
- **It moves with you.** Every question is tagged with its node, so 📍 *you are here* moves as you go. Covered nodes fill in, answer dots show how each one went (green / amber / red), and a small dot shows your mastery of that node's concept. A step counts as covered after a right answer, and its level is written on it.
- **It changes when it was wrong.** If teaching shows a missing foundation or something you already know, the tutor redraws the map (progress is kept, and the reason is shown under the map). "A map that can't change is a wrong map."
- **Click a node** to see what it builds on, then *▶ Work on this next*, *✓ I already know this* (it checks you quickly first), or *❓ Why is this on the path?*
- **It carries over.** An unfinished plan is offered at your next session in that course (*↻ Continue…*).

The planning rules live in `uniharness/prompts/base.md` ("The plan"), and the model is in `plan.py`.

## Interactive learning (beyond chat)

- **Question cards.** Every question gets an answer box: if the tutor asks one in plain text, the app adds the box. Checks, predictions and probe questions come as cards: multiple choice, free text, or a number (with tolerance). Each card has a box for your reasoning, which can be messy, and a confidence rating from 1 to 5. The correct answer stays hidden from the page; the server grades the card and tells the tutor. A confident wrong answer is treated as a misconception to fix.
- **Coding questions.** You get a small editor (Tab indents). **▶ Run tests** runs hidden tests against your code in a sandboxed subprocess. Then you submit. The tests are checked against a reference solution before you ever see the question.
- **🧮 Solve panel (math, physics, circuits).** Instead of typing just a final number, you work the problem out line by line in a **visual equation editor** (MathLive; no LaTeX needed). Type `/` for a fraction, `^` for a power, `sqrt`, `pi`, `omega`…, or use the ⌨ math keyboard. Enter starts a new line. Every line is checked as you type:
  - ✓ follows from your earlier lines (rearrangements, substitutions)
  - ✗ algebra slip: this line doesn't follow
  - NEW: a relation you brought in (a law, a definition); the tutor judges it
  - ⚠ units don't match ("you're adding a voltage to a current")
  
  The problem's **givens** appear as chips you click to insert. Any line made of known quantities shows its value with units (`= 340.1 µA`). The final answer is graded as a formula or as a value with units: `2500 mV` = `2.5 V`; a missing unit, a wrong kind of quantity, an off-by-1000 prefix, a factor of 2π (ω vs f) and sign slips are all called out. **💡 Hints** come one at a time (nudge → method → first step), and **😵 stuck here** asks the tutor about one specific line. After you submit, **🎚 What if…?** sliders sweep each given and plot the answer live (log axis for R, C, L, f), with the correct formula dashed if yours differs.
- **Writing equations anywhere.** Press **∑**, **Ctrl+M** or **Alt+=** in the chat box or any answer/reasoning box to open the equation editor. It's a visual editor (no LaTeX): `/` makes a fraction, `^` a power, `_` a subscript; `sqrt`, `pi`, `omega`, `int`, `sum`, `<=`, `->` and `+-` turn into symbols. Palettes cover basics, Greek, calculus, EE/signals (jω, ∠, ℱ, ℒ, δ(t), u(t)), vectors and matrices, and logic and sets. Enter inserts the equation. Double-click an equation already in the chat box to edit it. A live preview above the chat box shows how your message will look, and your own messages render as real math.
- **Mode descriptions.** Every mode in the sidebar shows a one-line summary of what it changes; hover for the full description.
- **Code-training blocks.** Three short drill formats, all auto-checked:
  - **🔮 Predict the output.** Trace a snippet and write exactly what it prints. Errors count as output. Then see the real output and run it.
  - **🧩 Arrange the code (Parsons puzzles).** Drag shuffled lines into order and set their indentation (drag sideways or use ⇤ ⇥). A few decoy lines target common mistakes. Each line gets its own feedback: green right, amber wrong indent, red misplaced, purple decoy. If the tutor attached tests, any order that passes them counts.
  - **✏️ Fill in the code.** Type into the blanks that carry the idea. Answers are checked against accepted answers (ignoring spacing and quote style) or against hidden tests.
- **`/code` training track.** A gym for any programming skill: lists, numpy, recursion, C pointers, DSP code. It climbs a ladder: predict → arrange → fill in → fix a bug → write it → use it in a new context. Two right in a row moves you up a rung; a miss gets a smaller drill on exactly that mistake, and a confident miss is treated as a misconception to come back to.
- **Interactive demos.** The tutor can build a small HTML/JS simulation, such as a step response with a damping slider. It runs inline in a sandboxed iframe with no network access.
- **`/anatomy` isometric figures.** A helper: it never leads a lesson, it draws while another mode teaches. In a lesson it makes small, quick machines by itself; ask for a big one when you want the full detail. Ask for a figure that explains an idea, and the tutor builds a real working object whose mechanism *is* the concept: a cache key becomes a pin-tumbler lock, a rate limiter a coin-fed machine. It's made of many small shaded parts, with a live readout and calm motion you drive with the pointer and keyboard. It runs in the chat, sandboxed. The tutor writes a Node build script with the bundled [Anatomy](https://github.com/wheresryan22/anatomy) kit (MIT; see `licenses/`), runs its geometry audit and, if Chrome is installed, screenshots and close-ups to check its own work. Needs **Node.js 20.10+**. A figure takes anywhere from several minutes to an hour.
- **Annotated figures.** The tutor can cut out part of a page from your course PDFs and draw arrows, boxes and labels on it ("look *here*").
- **Side questions.** Use 💬 **Aside**, or select any text in the lesson and click *Ask aside*. You get a quick answer in a side panel, and the lesson's flow and plan stay as they were.
- **Branches.** For more than a quick question, use 🌿 **Branch** (top bar, or select text and click *🌿 Branch*). It opens a new conversation about that topic. The tutor there knows the whole lesson so far, so you can go as deep as you like, with checks. The lesson stays exactly where you left it. **↩ Back to lesson** returns you there, and the lesson's tutor gets a short summary of what you covered so it can build on it. Branches show up in the lesson as a marker you can click to reopen.
- **Explanation first, then the next question.** When you answer a card, the tutor's feedback is shown first and the next question card appears below it once the reply is finished.
- **Dictation.** The 🎤 button sits on the composer and on every reasoning box. **EN/HE** switches the language. Once 🎧 Talk is set up it runs on your own computer, in any browser. Before that it uses the browser's speech recognition (Chrome or Edge).
- **Drawing pad.** 🖊 opens a canvas for circuits, diagrams and handwritten math, with pens, colours, an eraser and undo (Ctrl+Z). The sketch is attached to your next message as an image. **Optics stamps** let you sketch a setup in seconds: an optical axis, object/image arrows, rays (Shift for horizontal), dashed virtual rays, converging/diverging lenses, concave/convex/plane mirrors, stops, screens and labelled points (F, F′, C). Stamps snap onto the axis.
- **🧮 Engineering calculator** (top bar). Type like you would on paper; units are tracked and checked:
  - `10 kΩ * 2 mA` → `20 V`, `12 V * 12 V / 8 Ω in W` → `18 W`, `c / 2.4 GHz in cm`, and `5 V + 2 A` gives an error (a voltage plus a current).
  - SPICE suffixes `4.7k 10n 2.2u 1meg`. Milli needs a unit (`5 mA`), since a bare `m` means metres.
  - `R1 = 4.7k` stores a variable (chips under the history), `ans` is the last result, and `R1 || 10k` is a parallel combination.
  - Complex with `j`: `1/(j 2 pi f C)`, `(3+4j) in polar` → `5 ∠ 53.13°`, plus `abs()`, `arg()`, `Re()`, `Im()`.
  - `dB()`, `log10`, `ln`, trig with `deg`. Constants: `c q k_B eps0 mu0 h g N_A V_T`.
  - Live preview as you type, ↑/↓ for history, and **→ chat** drops a result into your message. A keypad of units and functions covers mouse use.
  - **🎨 Parts tab:** the nearest E12/E24/E96 value (with error and the neighbours) and the resistor colour bands.
- **🔌 Circuit lab.** A circuit simulator that works like Falstad/CircuitJS, built in (works offline). Open it from **🔌** in the top bar, or get a live circuit from the tutor right in the chat.
  - **Draw:** pick a part (or press its key) and drag on the grid. Parts: wires `W`, resistors `R`, capacitors `C`, inductors `L`, DC sources `B`, AC/signal sources `A` (sine, square, triangle), current sources `I`, ground `G`, switches `S`, diodes `D`, LEDs `E`, NPN/PNP `N`/`P`, N/P-MOSFETs `M`/`K`, op-amps `O`, voltmeters `U`. `R` rotates, Del deletes, Ctrl+Z undoes, double-click edits a value (`4.7k`, `10u`, `1meg`), and the wheel zooms.
  - **Run** (Space): real-time transient simulation with **moving current dots** and **voltage colours** (green +, red −). Hover anything for V, I and P; click a switch to flip it; LEDs glow with their current.
  - **📈 Scope** any node voltage or part current; **🎚 sliders** tweak values while it runs.
  - **DC op** labels every node with its operating-point voltage; **AC sweep** draws a Bode plot (gain and phase, with the −3 dB point).
  - **💬 Ask the tutor** sends the circuit (netlist, node voltages, scope readings) into your message.
  - Examples: divider, RC charging, RLC ringing, rectifier, LED, common-emitter amplifier, inverting op-amp, RC low-pass.

  The engine is modified nodal analysis like SPICE: trapezoidal integration, Newton–Raphson for diodes, transistors and op-amps (with rail saturation), and a small-signal AC analysis. It's checked against hand calculations (`tests/js/`).
- **Optics ray diagrams.** For geometric optics the tutor draws *traced* diagrams with `draw_optics`, not hand-waved sketches. It supports thin lenses, mirrors, refracting surfaces, stops and screens, an object or an incoming beam, and principal, fan or marginal rays. Real and virtual images (with dashed back-extensions), intermediate images in multi-lens systems, and F, F′ and C are all marked. The tutor gets the computed image positions and magnifications, so it checks its algebra against them. It can also hide the image and ask you to predict it first.
- **Refraction diagrams.** `draw_snell` draws light at a flat surface with exact angles, up to four side by side: below, at and above the critical angle. It can hide the outcome so you predict it first.
- **Optics code.** Inside `run_python`, the tutor has `optics`: ABCD matrices, the thin-lens equation, Snell, Fresnel, Brewster, thin films, Gaussian beams (q-parameter), single slit, double slit, gratings, Airy, and angular-spectrum propagation.
- **Flashcards.** Use `/flashcards`, or the tutor adds cards while you learn. 🃏 reviews the cards that are due, with spaced repetition (SM-2: Again/Hard/Good/Easy, keys 1–4). Grades also feed the mastery model.
- **Practice from memory.** In 🧠, open any fact, concept or mistake, then click **＋ Practice set**. **🏋️ Practise N selected →** starts a practice session on exactly those.

Guard rails: during the opening probe, the tutor can only ask questions. It can't plan, teach or write to memory until it has finished assessing you. It can't finish with fewer than two questions, and it can't ask its first teaching question until the map is drawn. The app refuses these itself, whichever agent runs the tutor. Until you confirm the plan, it can't start teaching from it. Extracted memory runs through an **identity auditor**, which checks that "the same fact" really is the same fact before merging.

## 🎧 Talk: a tutor you can speak with

Click **🎧 Talk** under the message box and speak. It answers when you pause, and you can interrupt it. It's the same tutor, with the same check, map and memory. Questions are read out, and your spoken answer goes into the box: say "B", a number, or a whole explanation.

- **Only listen:** 🔊 **Read to me** reads every reply and question out loud while you type and click as usual. The microphone stays off. It stays on until you click it again.
- **Hear a word:** select any text and click **🔊 Say it**, or click **🔊 Read** on any message or question to hear just that one (click again to stop). In a language lesson the tutor gives you words to hear, hear slowly, and say back.
- **Audio lessons:** `/podcast` turns a topic, a lesson or your files into a conversation between two hosts. You get an MP3 to download and the script to read along.
- **Languages:** English, Spanish and Hebrew, also mixed in one sentence.
- **It runs on your computer.** Free, no key, and the sound never leaves it.

Install it once with `uv sync --inexact --extra voice` (add `--extra voice-gpu` for faster Hebrew listening on an NVIDIA card), then click 🎧 Talk and **Download**: about 0.6 GB for English and Spanish, 2 GB more for Hebrew. Python 3.11 or newer is needed for the Hebrew voice.

| Part | Model | Measured on a laptop (8 threads, MX450) |
|---|---|---|
| Listening, English and Spanish | Whisper small | about 1.2 s a sentence |
| Listening, Hebrew | ivrit.ai Whisper large-v3-turbo | about 2.6 s on the graphics card, 5 s without |
| Speaking, English and Spanish | Kokoro | about 3× faster than speech |
| Speaking, Hebrew | Phonikud + Piper | about 12× faster than speech |

The Hebrew voices and `phonikud-tts` are for **non-commercial** use.

## Getting things done: homework, exams, Moodle, phone

### 🎓 Moodle
Click **🎓 Moodle** in the sidebar (next to *+ files*) enter your university's Moodle address, and connect once, with one of:
- **Username & password.** The password is sent only from this app, on your computer, to Moodle, once, to get an app token. It's never saved; only the token is kept, in `data/moodle.json`.
- **A token** from Moodle → your profile → Preferences → *Security keys* (the "Moodle mobile web service" key).
- **The single sign-on link**, if Moodle signs you in through a university page (instructions in the dialog).

Then pick which Moodle courses to sync and where each one goes (an existing course, or a new one). Every 6 hours (and on *Sync now*):
- new and changed **course files** (PDFs, notes, homework, past exams, code; not recordings) download into `data/courses/<course>/materials/moodle/<section>/` and are **added to memory**;
- **assignments** (with their text and attached files) and **quiz deadlines** appear under **Upcoming**, and the tutor knows about them.

It uses Moodle's official web-service API (the one the Moodle phone app uses). If a site has that API switched off for students, the dialog says so; you can still add files by hand.

### 📥 Homework agent (`/homework`)
Click a deadline under **Upcoming**, attach an assignment PDF, or just type `/homework`. The tutor:
1. splits the assignment into its problems, with honest time estimates and the concepts each one tests;
2. spreads them over the days before the deadline in ~45-minute sittings, keeping the last day for `/verify` (you get a checklist and a day-by-day plan; progress shows in the sidebar);
3. coaches each problem: the solve panel for calculations, Socratic hints, and teaching the idea on a *different* example when you're stuck.

**It never writes a solution you could hand in.** It's there to make *you* able to solve it.

### 📝 Past exams and timed mock exams (`/mock`)
The tutor reads the course's past exams (files named like *exam*, *moed*, *מבחן*, *בחינה*, *מועד*…) and shows **what the exams actually test**: topics by share of points, next to your own mastery, plus typical questions and question types. Then it writes a **mock exam** in your lecturer's style (new questions, answers checked first) and starts a **countdown**. Hints, side questions and feedback are off until you submit (or time runs out). Then you get points per question, what cost you the most, and a focus list.

### 📱 Phone buddy (Telegram)
Click **📱** in the top bar. Make a bot with @BotFather (30 seconds), paste its token, and press Start in the bot. From then on:
- `/review`: due flashcards with Show / Again / Hard / Good / Easy buttons (the same deck and spaced repetition as the app)
- `/due`: deadlines, homework and review count
- anything else: ask your tutor, with the same memory (it's a "📱 Phone" session in History; math comes as Unicode, since Telegram can't render LaTeX)
- one **daily nudge** at a time you choose, *only* when something's actually due

The bot runs from this computer (no server anywhere), and only answers the one chat you paired with a one-time code.

### Nothing gets lost
- **Automatic wrap-up.** Starting a new session, switching sessions, closing the tab, or 20 quiet minutes wraps the old session up in the background: the rest of what you learned goes into memory, and a two-line summary is saved for next time. `/done` still works too.
- **No subject needed.** Sessions without a subject still count towards mastery, reviews and plans. File one under a subject later (`/subject Signals`) and its progress moves along.

## Hebrew (RTL)

- **The whole app in Hebrew or English.** Click **עברית** / **English** at the top of the sidebar; it switches right away. The first time, it follows your browser's language. Your chats, subjects, files and notes are never translated. The circuit lab and the presentation page are still in English. To fix or add a translation, edit `uniharness/web/i18n.js`.
- **Every paragraph picks its own direction.** Hebrew reads right-to-left and English left-to-right, even in a mixed message. Lists and quotes follow their first word; text boxes follow what you type.
- **Math and code always stay left-to-right**, so $\omega_c = 1/RC$ inside a Hebrew sentence comes out the right way round.
- **Backwards PDFs are fixed.** Many Hebrew lecture PDFs store text in visual order, which extracts as "לגעמה". Pages like that are detected from final letters (ם ן ץ…) that sit at the start of words, then flipped. Formulas and numbers inside them are kept intact.
- **Reply language** is set by `language:` in your profile: `auto` (the tutor answers in whatever language you write in; this is the default), `Hebrew` or `English`. In Hebrew, the first time a technical term comes up, the tutor writes its English name next to it: התנגדות (resistance).
- **🔤 terms** under the course picker is a Hebrew ↔ English glossary for each course, so the lecturer's Hebrew and the textbook's English line up. The tutor adds terms as you go (`glossary_add`) and uses them from then on. You can also add or remove terms yourself.

## Subjects: you decide

**Subjects are optional.** Make one (the sidebar, or 📚 Library) when you want to keep files, notes and progress together. Add files with **+ files**. If your source uses its own notation, write it in `data/courses/<subject>/conventions.md` (on disk, subjects live in `courses/`). `/` opens the command menu.

- **🔒 Subject lock** (under the subject menu, on by default): the tutor never switches or creates a subject by itself. It only mentions it in one line when a topic seems to belong elsewhere. Click it to let the tutor switch.
- **Picking another subject mid-session** asks what you mean: *start a new session there* (this one stays put), *move this whole session there* (it was filed wrong; its memories and progress move too), or *continue here in the new course from now on*.
- **Moving old sessions:** in History, hover a session and click ⋯, or click the subject badge at the top of a session. The History filter shows all courses, this course, or one course.

## Switching agents mid-conversation

Click 🤖 at the top to pick which agent answers **in this conversation**: Claude Code, Codex, Gemini CLI, a local model, or the API. The new agent gets the whole conversation so far, including what the previous agent said and which tools it used, and a divider marks where the switch happened. Other conversations keep their own agent. *Default agent & settings…* in the same menu sets the agent for new conversations.

Claude Code keeps its own copy of a conversation. If another agent answered in between, UniHarness starts it a fresh session with the full history instead of resuming its outdated copy.

What the new agent gets: every message, each tool call with the start of its result (e.g. what `run_python` printed), a line where each switch happened, and a note that it is the same tutor continuing, so it keeps the plan and the level instead of starting over. The plan map, probe assessment, open problems and memory are part of every agent's instructions anyway. Long conversations are passed on as a summary plus the most recent part (see [below](#model-effort-and-context)). API agents get the conversation as real messages.

### Tools load when needed

Every message carries a small core of tools (question cards, Python, memory, materials, modes). The rest come in groups (plan map, practice panels, circuits, optics, slides, homework/exams, web), each with its own instructions. A group loads when the mode needs it, when your message is clearly about it ("RC circuit", "עדשה"), when your subject or the current plan step is about it (optics and circuits), or when the tutor asks for it (`more_tools`). Once loaded, a group stays for the rest of the session. In a fresh session this roughly halves the fixed per-message overhead (tool descriptions plus system prompt, measured in characters).

## Model, effort and context

**Long chats stay light.** An agent rereads the whole chat with every message, PDFs and pictures included. Once a chat's context passes 60k tokens (`UNIHARNESS_COMPACT_TOKENS`), its older part is left to the brain: from the next message every agent gets what the brain holds of this chat (the facts taught, your answers, what you asked for in your own words) plus your last five or more messages with their replies, word for word. No model writes a summary; anything the brain hasn't read yet is read into it first. You still see the whole chat, and the tutor can look things up in it and in the brain. What changes from message to message (the time, relevant memory, your progress, the plan) travels beside your newest message, and Claude Code is only told what's new, so the rest can be reused from the cache.

**The next move is worked out in code** (`coach.py`): repair a miss before moving on, check weak ground before building on it, go on when a step has landed, bring back what's due. The tutor sees it as a suggestion; what you ask for comes first.

- In the 🤖 menu, **Model & effort** sets these for this conversation only. Use a faster model or lower effort for quick questions, and raise it for proofs and debugging. Claude Code and the Anthropic API support Low to Max; Codex Low to XHigh; OpenAI-style endpoints Low to High; Gemini CLI has no effort setting. For **Codex** the model list is the one your ChatGPT plan offers, read from Codex's own cache (`~/.codex/models_cache.json`, refreshed whenever Codex runs); *Default* shows the model in `~/.codex/config.toml`, and the context meter uses that model's real window. The default effort for new conversations is in *Default agent & settings…*.
- If a model refuses an effort level, the reply uses the model's default, you're told once, and that level isn't sent again for that model.
- The **context meter** next to Send shows how full the context was on the last reply: an exact count for Claude Code, Codex and the API; an estimate of what was sent for Gemini. For exact counts, **Tokens** beside it splits the last reply into cached input, uncached input and output. From 80% a **Fresh chat** button appears; the old chat is wrapped up into memory first.

## Seeing the model think

While the tutor reasons, a muted **💭 Thinking…** panel streams above the answer. Once it answers, the panel folds into **💭 Thought for 8s ▸**, which you can open later, also after a reload. This is the summary of its reasoning that each agent provides: Claude Code, Codex, the Anthropic API, and local reasoning models through an OpenAI-style endpoint. Gemini CLI doesn't pass its thoughts on. Turn it off with *Show the model's thinking* in *Default agent & settings…*. If a model can't show its thinking, it's turned off for that model after one message.

## Presentations (`/present`)

The tutor builds talks you'll actually give, like a final-project defence or a seminar, using Claude's presentation method. It agrees an outline with you first (one message per slide, titles that state the point, about 1.5–2 min per slide). Then it builds the slides with a theme picked for your topic, a visual on every slide (numbers, equations, steps, comparisons, real charts, your plots) and speaker notes. It checks that every slide fits and that the timing matches your talk length.

- **In the app:** the slides open in a viewer. **Present** goes full screen (F, arrow keys, B blanks the screen). **Presenter view** opens a second window with your notes, a timer and the next slide; the two windows stay in sync. Double-click any text to edit it, and ↶ undoes. The tutor sees your edits.
- **⤓ PowerPoint** downloads an editable .pptx: real text boxes, native charts, and speaker notes in the notes pane. Equations are high-resolution images, and the LaTeX source is kept in each image's alt text. **⤓ PDF** prints one slide per page.
- **Rehearsal:** say what you'd say slide by slide and get timing and feedback, then face 4–6 examiner questions.
- Hebrew slides are laid out right-to-left. The method is adapted from Anthropic's pptx skill (Apache-2.0); see `licenses/`.

## Memory: one graph (graph RAG)

**Fixing what's filed where.** Each memory is tagged with the course you were studying when it was taught. Switching a session to another course keeps the earlier teaching in the old course. To fix a mistake: in the brain view's colour key, click **manage** next to a course to see its memories grouped by lesson. Tick the ones that don't belong, then move them, remove them from the course, or delete them. You can also move a whole lesson at once. Clicking a single memory shows its course chips (✕ removes one) and *Move to…* / *Also belongs to…* menus.


Everything UniHarness remembers is **one graph**, which it calls the brain:

| Node | What it is | Stored in |
|---|---|---|
| ● **fact** | a self-contained statement learned in a lesson, a lecture file or a web source | `brain/graph.json` |
| ■ **concept** | an idea you're learning, with your mastery per course and when it's due for review | `learner.json` |
| ▲ **mistake** | a specific misconception that was caught (especially confidently wrong answers) | `learner.json` |
| ◆ **lesson** | a past session: title, date, summary, what it taught and practised | `sessions/` |
| ▪ **source** | the lecture file or web page facts came from | facts' sources |
| ★ **deadline** | an exam or quiz, linked to the concepts its topics name | `learner.json` |
| ⬡ **course** | course hubs | `courses/` |

They're linked by typed edges: *because* (reasoning chains between facts), *about* (fact → concept), *mistake* (misconception → concept), *needed for* (concept → concept, **learned from your plan maps**), *taught* / *practised* (lesson → fact / concept), *from* (fact → source), *tests* (deadline → concept), and course links.

**Retrieval is graph RAG.** On every message, a word search (BM25 + fuzzy trigrams, with Hebrew's one-letter prefixes like ה and ו also stripped) and, when the multilingual-e5-small model is installed, a meaning search find matching nodes of *any* type; their two rankings are merged by place. Activation then spreads three steps along the weighted links, normalised so course hubs don't flood everything. The best nodes of each type go to the tutor as a structured brief:

> *Facts already in your memory* (with their reasoning) · *your state on these concepts* (and what they build on) · *misconceptions caught before* · *past lessons on this* · *sources to cite* · *related deadlines*

So asking about the distribution of X+Y in Probability also brings back the convolution facts you learned in Signals (via a "needed for" link), the misconception you had last week, the lesson where you did flip-and-slide, the lecture page to cite, and the midterm that tests it.

**It stays in the subject you're studying.** Every memory knows its subjects (a concept takes those of its facts, lessons, mistakes and plans). A search in a subject looks at another subject's memories only when the two are known to be connected:

- a memory they share, such as a concept used in both;
- a plan in one that builds on a concept of the other (the Signals → Probability example above);
- a page connection the tutor read and explained (*save_connection*);
- a link you confirmed: the tutor proposes it ("Italian builds on your Spanish") and saves it with *link_subjects* once you agree.

Similar wording alone never opens another subject, and a match there counts less than one in the subject itself. A new subject with nothing in it yet gets no memory note at all. `brain_search` follows the same rule, unless you ask it to look at all your subjects.

**Checking it:** `scripts/memory_bench.py` runs your own questions (`data/memory_bench.json`) through the same retrieval and reports, for each, which expected memories came back, any from an unconnected subject, and the note's size in tokens.

**How it fills up:** the tutor writes facts as steps land (`brain_add`); a background extractor reads what was taught (in long sessions and at `/done`); course files and web pages can be imported; the learner model, lessons, plans and deadlines join automatically.

**My mistakes:** 🧠 (Ctrl+B) opens on the questions you missed, by subject: the question, your answer, the right one (hidden until you ask) and what the tutor told you. **Go to this question** takes you back to that exact spot in the lesson. You decide when one is sorted out, or that it wasn't a mistake. The list comes from your own answers in your chats (`mistakes.py`), so deleting a chat removes its mistakes too.

**Same idea?** One idea can get saved under two names ("critical angle" and "זווית קריטית"), which splits your answers. Every concept therefore has one permanent id and any number of names. 🧠 → **Same idea?** finds doubles and you decide; joining works out your mastery again from all the answers, and can be undone. During a lesson the tutor sees similar names before it adds a new one, and joins them only when it's sure. A similarity score never joins anything by itself. While a pair waits on the list, memory already treats it as a weak link: a question in Hebrew can still reach what you learned in English. Your answers stay on each name until you decide, and a waiting pair never opens another subject.

**Browsing:** **Memory map** in 🧠 puts your memory in the middle and a coloured circle for each subject around it, with its main ideas as dots (the ones that need work first). Click a subject and it moves to the middle, with its own ideas around it; click any dot to see how well you know it and what to do next. A filled dot is something you've been tested on, brighter when you know it well; a red ring means it needs work. (`web/hubmap.js`)

**Watch your memory fire.** Whenever the tutor recalls memory for your message, the recalled neurons light up (the direct matches first, then what they're linked to) and pulses travel along the links between them: the graph-RAG walk, made visible. If the 🧠 view is closed, the 🧠 button pulses and the firing replays when you open it.

The **3D** button shows the same memory as a 3D cloud that slowly turns: drag to orbit, scroll to zoom, click a dot to fly to it (the app remembers your choice). 3D needs WebGL; without it you stay on the map.

The memory graph view also lets you toggle layers (facts, concepts, mistakes, lessons, sources, deadlines, courses), filter by course or session, search, and click any node. Concepts show your mastery per course and their mistakes and prerequisites; lessons can be reopened or turned into a recap quiz; mistakes have *Check if I still think this*.

The files stay the source of truth; `memory.py` joins them into the graph and caches it until something changes. The extractor model is `UNIHARNESS_BRAIN_MODEL`, or pick a separate agent for background brain work in 🤖.

## Your own modes

A mode is a Markdown file. Put it in `data/skills/` and it appears in the sidebar and the `/` menu:

```markdown
---
name: derive-it
command: derive
description: Derive a formula with me doing each step.
---
Instructions for the agent, in plain language…
```

Add `probe: true` to the header to make the mode start with the probe phase. `probe: once` is for a mode that shapes how a lesson is taught: it starts with the check too, but joins a lesson that already has a map. `task: true` is for given work such as homework or slides: no check. A file with the same `name` as a built-in mode **replaces** it, so you can make `/grill` harsher or `/teach` slower without touching code. See `examples/skills/derive-it.md`. The built-in modes in `uniharness/skills/` are good templates.

## How you like to learn

Click **⚙ How I like to learn** for a short form, or edit every setting in `data/profile.yaml`. Everything there goes into the agent's instructions on every message:

```yaml
language: English            # math always stays in LaTeX
attention:
  enabled: true
  chunk_words: 120           # max new material before you're asked something
  one_question_at_a_time: true
  break_every_minutes: 25
  park_tangents: true
  ...
about_me: |
  Free text: how you learn, what annoys you, what works.
```

## Your data

Everything is plain files in `data/` that you can open, edit, back up or sync:

```
data/
  profile.yaml                  how you like to be taught
  learner.json                  how well YOU hold each concept (mastery, misconceptions, reviews, exams)
  concepts.json                 the concept list: other names for one idea, and what you decided about them
  brain/graph.json              the knowledge graph: propositions + reasoning chains, all courses
  courses/<course>/
    conventions.md              your lecturer's notation, always in context
    materials/                  PDFs, slides, homework, photos
    notes/                      summaries, cheat sheets, exam plans the agent saved
  skills/                       your own modes
  sessions/                     every conversation, plus generated plots
  trash/                        what you deleted, until you empty it
```

Change the location with `UNIHARNESS_DATA=/path/to/folder`. Point it at a synced folder (Drive, Dropbox) to use the same data on two computers.

### Back up to Google Drive

Your data is never committed to git, so turn on backups (what's stored and sent where: [PRIVACY.md](PRIVACY.md)):

1. Open **📚 Library → ☁ Backup** and click **Connect Google Drive**.
2. Choose your Google account and allow access. If Google shows a checkbox for Drive files, tick it.
3. Click **Back up now**.

After that, UniHarness backs up once a week while it's open. If it was closed when a backup was due, it runs soon after you next open it.

- **Where it goes:** a folder called `UniHarness backups` in your own Drive. UniHarness can only see files it created there.
- **What's kept:** the newest backup. The previous one moves to Drive's trash once the new one is safely uploaded.
- **What's left out:** sign-ins, API keys and agent settings. Connect those again on a new computer.
- **Encryption (optional):** click **Encrypt with a passphrase** before you back up. Keep the passphrase somewhere safe: without it, nobody can open the backup.

**To restore**, also on a new computer: connect the same Google account, click **Restore** next to the backup, then close UniHarness and start it again. What you had before is kept in `data/before-restore-<date>/`.

To back up to a folder instead, run `scripts/backup.sh <folder>`.

<details>
<summary>The page says Google Drive isn't set up (for people who publish their own copy)</summary>

This copy has no Google registration. Whoever publishes it does this once, for free:

1. In [Google Cloud Console](https://console.cloud.google.com/projectcreate), create a project and enable the **Google Drive API**.
2. In **Google Auth Platform**, register the app as **External** and add only the `drive.file` scope.
3. Fill in the home page and privacy policy under **Branding**, then click **Publish app** under **Audience**. In "Testing", Google disconnects users every 7 days.
4. Under **Clients**, create a **Desktop app** client and download its JSON file.
5. Save it as `~/.config/uniharness/google_client.json` to use it yourself, or as `uniharness/google_client.json` to include it for everyone who uses your copy. Restart UniHarness.

</details>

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

The tutor builds each turn's context from the active study mode, learner profile, session history, and relevant knowledge from the shared graph. Model backends can call study tools to search materials, check calculations in Python, or update a study plan.

| File | Role |
|---|---|
| `agent.py` | The loop, the system prompt, slash commands, context trimming |
| `backends.py` | Agent registry, settings (`data/settings.yaml`), status checks |
| `subscription.py` | Claude Code via the Claude Agent SDK (default) |
| `cli_agents.py` | Codex, Gemini CLI and custom agents: command building, output parsing |
| `openai_compat.py` | Any `/v1/chat/completions` endpoint, with UniHarness running the tool loop |
| `web.py`, `tools/web_tools.py` | Web search providers, page reading with URL safety, brain import with citations |
| `codex_thread.py` | Codex lessons: a live app-server thread per chat, with only UniHarness's tools |
| `toolhost.py` | UniHarness's tools as an MCP server (streamable HTTP) for any agent |
| `turns.py` | Shared turn recording: same history format whatever agent ran it |
| `llm.py` | Optional API-key backend (streaming, prompt caching) and a scripted fake for tests |
| `tools/python_exec.py` | Sandboxed-ish Python runner; plots go to both you and the model |
| `tools/materials.py` | Subjects, their files, text extraction, reading pages |
| `docindex.py` | Search index: words (BM25) + meaning (local embeddings), picture pages described in words |
| `plan.py`, `tools/plan_tools.py` | The plan map: validation (one goal, no cycles, nothing off-path), statuses, carry-over |
| `memory.py` | One graph of all memory: typed nodes/edges from every store, graph-RAG retrieval, export for the UI |
| `brain.py` | Knowledge graph: storage, dedupe/merge, graph-RAG retrieval, LLM extraction, imports |
| `tools/brain_tools.py` | `brain_search`, `brain_add`, `brain_node`, `brain_import`, `begin_probe`, `probe_done` |
| `search.py` | BM25 + trigram similarity used by materials and the brain |
| `prompts/probe.md` | The probe rules |
| `older.py` | Long chats: when the older part is left to the brain, and what agents get from it instead |
| `coach.py` | The next teaching move, from the plan, the answers and what's due |
| `concepts.py` | One list of concepts: permanent ids, other names, joining and undoing, finding doubles |
| `tools/learner.py` | Learner model + spaced repetition |
| `tools/session_tools.py` | Plan, parking lot, locked practice answers, mode switching, wrap-up |
| `prompts/base.md` | The teaching approach: edit it to change how it teaches everywhere |
| `skills/*.md`, `skills/<name>/SKILL.md` | The modes; a folder mode carries its own files (`skills/anatomy/`: the Anatomy kit, references and examples) |
| `voice.py`, `podcast.py`, `tools/voice_tools.py`, `web/voice.js` | Voice: listening and speaking on this computer, audio lessons, words to hear, the 🎧 Talk bar |
| `tools/figure_tools.py` | The figure workspace for `/anatomy`: read the kit, write and edit the build script, `run_node`, show the page |
| `server.py`, `web/index.html` | Local web app (FastAPI + server-sent events, KaTeX math, 3D memory view with three.js + 3d-force-graph, d3 maps, all bundled offline) |

To add a tool: write a function `(args, ctx) -> ToolResult`, wrap it in a `Tool(...)` with a JSON schema, and add it to a `TOOLS` list.

## Choosing the agent

Click **🤖** in the top bar (or edit `data/settings.yaml`, or run `uv run uniharness agents` to see what's installed and signed in).

| Agent | Runs on | One-time setup |
|---|---|---|
| **Claude Code** (default) | your Claude plan | `claude` → `/login` (bundled with the app) |
| **Codex** | your ChatGPT plan | `npm i -g @openai/codex`, then `codex login` |
| **Gemini CLI** | your Google account | `npm i -g @google/gemini-cli`, then run `gemini` once and sign in |
| **Custom agent** | whatever it uses | give a command template (see below) |
| **OpenAI-compatible endpoint** | local model, or that service's API key | pick a preset: Ollama, LM Studio, OpenRouter, OpenAI, Gemini API, or any `/v1` URL |
| **Anthropic API key** | pay as you go | `ANTHROPIC_API_KEY` |

**How every agent gets the same tutor.** UniHarness serves its own tools (Python checks, your materials, the brain, the learner model, plan, probe…) as an **MCP server inside the app**. Each turn, the agent gets the teaching instructions, the conversation so far, and a private link to those tools, which are auto-approved for that turn only. The agent's *own* shell/file tools stay locked down: Codex gets only the UniHarness tools (needs a recent Codex, tested with 0.179.0), and Gemini only trusts the UniHarness server. Codex and Claude Code keep a chat open between messages, so only what's new is sent; if that chat is gone, they get the history again. Because UniHarness keeps its own copy of the history, you can switch agents between messages and the lesson continues.

**Background brain work** (extracting knowledge into the graph) can use a different agent, e.g. teach with Claude Code but extract with a local Ollama model to save your plan's limits.

**Custom agents.** Anything that can connect to an MCP server over HTTP works. Give a command with placeholders:

```
myagent --mcp-url {mcp_url} --prompt-file {prompt_file} --model {model}
```

`{mcp_url}` is UniHarness's tool server for this turn, `{prompt_file}` holds the instructions + conversation (without it, the prompt goes on stdin), `{system_file}` holds just the instructions, and `{workdir}` is a scratch folder. Whatever the agent prints becomes the tutor's reply. `tests/fake_agent.py` is a 25-line working example.

## Web research

The tutor trusts sources in this order: **your course materials → your brain → the web**. The web fills gaps and keeps things current; it never overrides how your course does things.

- **Tools for every agent:** `web_search`, `web_fetch` (pages and online PDFs, in parts) and `brain_import_url` (reads a source into the brain as propositions that cite the URL; it shows up as 🌐 under "Where you met it").
- **Search provider:** DuckDuckGo works with no key. For heavier use, set `TAVILY_API_KEY` or `BRAVE_API_KEY` (both have free tiers), and *Automatic* picks it up.
- **Native search too:** Claude Code gets its own read-only WebSearch/WebFetch, and Gemini CLI has Google Search built in; Codex uses the UniHarness web tools above. These are covered by your plans.
- **Safety:** only http(s); addresses that resolve to your own machine or local network are refused, including via redirects; page text is passed to the tutor as untrusted data with an instruction to ignore any commands in it.
- Turn it off, or change provider, with 🤖 → *Web research*.

## Subscription, models & limits

The rest of this section is about the default agent, Claude Code. By default UniHarness runs through the **Claude Agent SDK**, which drives the Claude Code CLI bundled with it, signed in with your Claude account. Usage counts against your **plan's usage limits** (the same pool as Claude Code), not a separate bill. If you hit your limit, the app tells you; it resets on your plan's normal schedule.

- Claude Code's own tools (shell, file editing, web) are **switched off** for the tutor: it only gets UniHarness's tools (Python checks, your materials, the brain, the learner model).
- Each conversation continues one Claude Code session, so long lessons keep their context.
- Model: Claude Code's default for your plan. Pick one with `export UNIHARNESS_MODEL=opus` (or `sonnet`, or a full model name).
- The brain's background extraction uses `UNIHARNESS_BRAIN_MODEL` (default `sonnet`). It also counts toward your limits, and importing big PDF folders uses a fair amount, so import a few lectures first.

Prefer a pay-as-you-go API key instead? `export UNIHARNESS_BACKEND=api` plus `ANTHROPIC_API_KEY`. The top bar then shows a running cost estimate.

This is for running on **your own** account, for yourself. Anthropic doesn't allow products that let *other people* log in with their claude.ai accounts, so don't host it for others.

Other settings (environment variables): `UNIHARNESS_MAX_STEPS`, `UNIHARNESS_PY_TIMEOUT`, `UNIHARNESS_MAX_TOKENS`, `UNIHARNESS_KEEP_TOOL_RESULTS`, `UNIHARNESS_COMPACT_TOKENS`.

## Notes

- `run_python` executes model-written code **on your computer** (separate process, timeout, working folder inside `data/sessions/`). It's not a security sandbox; it's meant for math. Don't point the app at materials you don't trust.
- The server listens on `127.0.0.1` only. Don't expose it to a network.
- Tests: `uv sync --inexact --extra dev` then `uv run --extra dev pytest`. No login or key needed: they use scripted models, and if Codex / Gemini CLI are installed they also run the **real** CLIs against fake model servers to check the tools are actually called.
