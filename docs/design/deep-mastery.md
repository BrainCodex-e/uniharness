# Deep mastery: courses with units, longer lessons, and honest understanding levels

Status: **all six phases are built.**

Where the build differs from the text below:

- A lesson made before there was a course map isn't turned into a one-unit map. It stays as it is until the tutor draws the
  course map, and then moves into the unit it belongs to.
- The question card decides what an answer proves: a pick counts as `choice`, whatever the tutor claims.
- `coach.py` (the suggested next move) follows the loop too: it asks for the missing proof before the next step.
- University courses follow the syllabus or lecture order, and the tutor says so when a prerequisite is missing. This was
  the open question; it's one line in the prompt in `tools/groups.py`.
- Only units already started are in the memory graph. One that's only planned holds nothing to remember, and dozens of them
  would crowd out real memories. The course map itself is in the tutor's context anyway.
- The current unit's ×1.5 is applied after the best matches are picked, so it changes their order, not what matches. A
  question about an earlier unit still finds it. The old ×1.25 for the course is gone: a search now stays in the subject.
- "Weak match" (the note is left out) means: nothing from the subject itself, and the connected subject's best match shares
  fewer than 2 words with the message and scores below 0.83 in meaning. On real memories, related questions in the same
  language scored 0.85-0.93 and unrelated ones 0.77-0.82. A related question asked in another language can score 0.80, so
  it may get no note from a connected subject; `brain_search` still finds it.
- A unit's summary is kept on the unit (`course_map.units[].summary`), not as a separate lesson.
- The app picks the reviews (`reviews.py`): what's due from earlier units, a different unit each time. It suggests them
  with the first message and doesn't repeat it if the learner passes. Showing a missed step again in a later review gives
  the unit its `mastered` back, without a second unit check.

## The problem in one paragraph

UniHarness teaches every subject as one short lesson aimed at one goal. Spanish, a whole language, became one plan with
7 steps and 2–3 questions per step. That's not a slip by the tutor: the instructions ask for it, the data has no level
between "course" and "lesson", and the code marks a step as covered after a single question, even a wrong answer. The
goal of this design is that the learner **masters** each subject: they can recall it on their own, explain it in their own
words, and solve a hard problem with it or say it themselves, and still do so days later.

## What the code does today (the evidence)

| Where | What it does | Effect |
|---|---|---|
| `tools/groups.py`, plan prompt | "**Minimal tree**: … nothing off the path is taught however interesting." "A map, **not a syllabus**." | The tutor plans the shortest path to one goal, never a full course. |
| `prompts/probe.md` §8 | "Usually 2–6 questions." | Fine for one lesson. There's no course-wide placement. |
| `learner.json → courses.<slug>.active_plan` | One plan per course. `courses/<slug>/course.yaml` holds only `name` and `lecturer`. | No units/subjects inside a course anywhere. |
| `plan.py · status()` | A node is `visited` (covered) once it has **one** `check` or `review`, whatever the outcome. | A wrong answer still moves you on. |
| `plan.py · focus()` | The plan is `completed` after **one** correct check on the goal node. | "Done" after one question. |
| `tools/learner.py · _move()` | Correct answer: mastery += 30% of the gap; ≥ 0.75 is "solid". | 3 right multiple-choice answers after being taught = "solid". |
| `ask_question` | Question kinds `choice`, `free`, `number`; the kind isn't passed to the learner model. | An easy pick counts the same as a sentence you wrote yourself. |

The Spanish lesson (`data/sessions/20261228-171955-a73f.json`) shows all of this: 7 nodes, 13 questions in 76
messages, "Spanish pronunciation: solid (0.80)" after two multiple-choice questions.

## Decided

- **Mastered** is defined below: active recall, own words, and a hard problem or saying it yourself.
- **The learner decides when to move on.** The tutor never blocks; it recommends, from the evidence it has gathered,
  how well they understand and whether they're ready.
- **A block lasts as long as understanding takes.** No fixed length in time, questions or sessions.
- **Every unit is checked and gone over.** Placement sets where to start and how fast, never which units to skip.
- **Next after this design:** the memory problems (see the memory-loop trace and §6).

## What "mastered" means

A concept is **mastered** when the learner can do all of these **on their own**, with no options to pick from, no
hints and no worked example in sight:

1. **Recall it actively:** bring the concept back from memory when asked, unprompted. A blank answer box, not a list
   of choices.
2. **Explain it in their own words:** not the tutor's wording repeated back. The tutor checks it against the key points
   the explanation has to contain.
3. **Show it in the way the subject is used:**
   - **Engineering, science or maths:** solve a **hard** question. Hard means several steps, a context they haven't seen,
     and combining this concept with at least one other, without hints.
   - **A language:** **say it themselves**: build and say (or write) the sentence from a prompt in their own language,
     with no word bank.
   - **Anything else:** apply it to a new case the tutor hasn't shown.

Multiple-choice picks still help the tutor see where the learner is, but they never prove mastery on their own.

**Staying mastered:** a later spaced review keeps the status. A wrong review drops the concept back to `learning`
and brings it back into lessons.

**Each course has a kind,** so the tutor knows which proof to ask for: `kind: language | engineering | other` in
`courses/<slug>/course.yaml`. It's set when the course is created (the tutor proposes it, the learner can change it).

## The design: three levels

```
Course (Spanish)                       course map: made once, redrawn as needed
└── Unit (Café and food)               a subject inside the course: its own goal, as long as it takes
    └── Step (Polite requests)         a node of the unit's lesson plan
        └── Teaching loop              predict → explain → example → practice → recall and explain → prove it
```

### 1. Course map (new)

Made right after the course's first opening check: a dependency map of **units** that covers the whole subject, not
only the first goal.

- **Size follows the subject:** a language gets 20–40 units (sounds, greetings, café, numbers, present tense, stem
  changes, ser/estar, past tenses, …), a university course follows its syllabus or materials (one unit per topic or
  lecture), and a small skill may have 3–5 units.
- **Each unit has:** `id`, `title`, `goal` (one sentence: what you can do after it), `concepts` (learner-model names),
  `prereqs` (unit ids), `status` (`later` · `ready` · `current` · `learned` · `mastered`), `plan` (its lesson plan once
  started), `learned_at`, `mastered_at`.
- **The opening check sets where to start and how fast, never what to skip.** Every unit is checked and gone over. A
  unit the learner already seems to know is gone over quickly (a short recap, then straight to its unit check), but it's
  still gone over and checked.
- **The map is a hypothesis**, like the lesson plan: it can be redrawn with a reason, and the same ids keep their history.

Stored in `learner.json → courses.<slug>.course_map`:

```json
{
  "version": 1,
  "goal": "Hold real conversations in Spanish: travel first, then everyday life",
  "current": "cafe-food",
  "units": [
    {"id": "sounds", "title": "Sounds and pronunciation", "goal": "Read any word aloud correctly",
     "concepts": ["Spanish pronunciation"], "prereqs": [], "status": "learned", "learned_at": 1798400000},
    {"id": "cafe-food", "title": "Café and food", "goal": "Order, ask and pay in a café by ear and by mouth",
     "concepts": ["ordering food phrases", "café / restaurant listening responses"], "prereqs": ["sounds"],
     "status": "current", "plan": {"…": "the unit's lesson plan, same shape as today's plan"}}
  ]
}
```

`active_plan` becomes the current unit's `plan`. Migration: an existing `active_plan` becomes the plan of a one-unit
map, and the tutor offers to draw the full course map at the next session.

### 2. Units: today's lesson plan, aimed at one unit

The existing plan code (`plan.py`, `plan_init`, the live map beside the chat) stays, but each plan now covers **one
unit**. Because the course map holds the full scope, the "minimal tree" rule is now right: it applies inside a unit and
stops the plan from wandering, while the course map stops it from being shallow.

- A unit plan usually has 6–12 steps.
- **A unit lasts as long as understanding takes:** one sitting or many. There's no time or question limit. "Continue
  Spanish" opens the current unit where it stopped.
- **Every unit ends with a unit check:** mixed questions over all its steps. It includes the mastery proofs (active
  recall, own words, and a hard problem or saying it) and one question from an earlier unit. The result shows the level
  for each step; steps that aren't mastered yet come back in reviews.

### 3. Steps: a fixed teaching loop and a recommendation

Each step runs the same loop. The tutor adapts how long each part takes, as long as understanding needs, but doesn't
skip parts:

1. **Predict:** one question before teaching (exists: `plan_focus type predict`).
2. **Explain** in small reasoning steps (exists: base prompt rule 3).
3. **Worked example**, then a **faded example** the learner finishes.
4. **Practice**, varied: different contexts, new numbers or words, one "spot the mistake". As many items as it takes.
5. **Recall and explain:** a blank-box question to bring the concept back, then "say it in your own words".
6. **Prove it:** a hard problem (engineering), saying it yourself (language), or a new case (other).

**The learner decides, the tutor recommends.** The tutor never blocks moving on. Whenever the learner wants to go on,
and whenever the tutor thinks they're ready, it gives a short **understanding level** with its reasons, taken from the
evidence gathered on this step:

| Level | What the evidence shows |
|---|---|
| `introduced` | taught; no answer yet |
| `recognises` | picks the right option, but no free answer yet |
| `recalls` | brings it back unaided in a blank box |
| `explains` | puts it correctly in their own words |
| `mastered` | recalls, explains, and solved a hard problem / said it themselves |

For example: *"You recall and explain it, but haven't solved a hard one yet: I'd do one more before moving on. Your
call."* The level is shown on the step in the lesson map. Moving on below `mastered` is fine. That step is simply
marked with its level, and its concept comes back in reviews and in the unit check.

**What changes in the code:** a wrong check no longer marks a step `visited`. Each step stores its level (worked out
from the recorded evidence, not just counted questions), and the plan's progress shows levels, not only "visited".

### 4. Mastery scoring that counts what was shown

`learner.record()` gets an `evidence` kind, and `_move()` weights by it:

| Evidence | Correct closes this much of the gap | Counts toward |
|---|---|---|
| `choice` (a pick) | 15% (was 30% for everything) | `recognises` |
| `recall` (blank box, unaided) | 25% | `recalls` |
| `explain` (own words, marked against key points) | 30% | `explains` |
| `hard` (multi-step, new context, combines concepts, no hints) | 40% | `mastered` (engineering) |
| `say` (built and said or written from their own language, no word bank) | 40% | `mastered` (language) |
| `apply` (a new case) | 35% | `mastered` (other kinds) |

- **The number and the level are separate.** The number (0–1) says how strong the evidence is and drives review
  dates. The level says *which kinds* of proof exist. A concept is `mastered` only with all its proofs, however high the
  number. That stops "3 right picks = solid".
- Partial and wrong answers keep today's rules.
- `plan_focus` and `record_learning` pass the evidence kind through. `ask_question` gets `recall`, `explain`, `hard`
  and `say` roles, each with a model answer and a marking guide. The voice agent's spoken answers record as `say`.

### 5. Reviews across units (interleaving)

- **Every session opens with 2–4 review questions** from earlier units that are due (`learner.due()` exists), at least
  one of them a recall or explain question.
- **Unit checks mix in one earlier unit.**
- **An earlier unit drops back** from `mastered` to `learned` when a review is wrong; it shows on the course map.

### 6. Memory and retrieval

The course map makes the memory easier to search too:

- **A new node type `unit`**, with edges `unit ─contains→ concept` (weight 0.5) and `unit ─before→ unit` (0.4).
- **Seeds from the current unit get ×1.5**, on top of today's ×1.25 for the course.
- **The memory note is left out** when no seed belongs to the current course and the best match is weak. Today a new
  course's note fills with other subjects' memories (see the memory-loop trace: "guitar chords" got optics and EEG,
  about 940 tokens).
- **When a unit is learned, its summary is saved as a lesson memory.** Later units retrieve the summary, not the chat.

### 7. Screens

- **Course map:** units as a dependency map, coloured by status, with "next review" dates. Opens from the subject in
  the sidebar and from the memory map (`web/hubmap.js`).
- **Lesson map (exists):** shows the current unit's steps. Each step shows its understanding level (introduced …
  mastered).
- **Unit check result card:** which steps passed, and what comes back in reviews.

## Prompt changes

| File | Change |
|---|---|
| `tools/groups.py` (plan prompt) | Keep "minimal tree" but scope it to **one unit**; add the teaching loop and the understanding levels (recommend, never block); drop "not a syllabus" (the course map is the syllabus). |
| new prompt group "The course map" | When to draw it (after the first opening check of a course, or when none exists), sizes by subject, using materials and syllabi, placing the learner. |
| `prompts/probe.md` | First check of a course: place on the course map (still short, 4–8 questions across units). Later sessions: 2–4 review questions instead of a full check. |
| `prompts/base.md` | The teaching loop; the mastery proofs by course kind; "a right pick isn't proof"; give an understanding level with reasons when the learner wants to move on. |
| `skills/teach-me.md` | Same loop, so modes don't teach shallower than the default. |

## New and changed tools

| Tool | What it does |
|---|---|
| `course_map_init` (new) | Draw or redraw the course map: goal, units, prereqs, placement. Same rules as `plan_init` (ids keep history, `reason` when redrawing). |
| `unit_start` (new) | Make a unit current; the tutor then draws its lesson plan with `plan_init`. |
| `unit_check_done` (new) | Record the unit check's result: a level per step; schedules reviews for what isn't mastered. |
| `plan_focus` (changed) | Takes the `evidence` kind; returns the step's understanding level so the tutor can recommend. |
| `plan_continue` (changed) | Continues the current unit of the course map. |
| `ask_question` (changed) | New `recall`, `explain`, `hard` and `say` roles, each with a model answer and marking guide. |

## Tokens

Deeper lessons cost more tokens per subject; that's the point. The design keeps the cost per message about the same:

- Long lessons hit compaction at 60,000 tokens (`older.py`), and the older part is replaced by a page from the brain.
- The course map goes in the context note only when it changes (with a tutor that keeps the chat itself, such as Claude Code, the note already sends only changed sections).
- The memory note is scoped to the current unit, and left out when it would be noise.

How much more a whole course costs has to be measured; I haven't estimated it.

## Build order

Each phase works on its own and can be tried before the next one.

1. **Understanding levels and scoring** (`plan.py`, `learner.py`, `plan_focus`, `ask_question`, course `kind`). Smallest
   change, biggest effect on "brushing by". Tests: a wrong check doesn't mark a step visited; right picks alone never
   reach `mastered`; an engineering concept needs a `hard` answer and a language one a `say` answer; a wrong review drops
   `mastered` to `learning`.
2. **The teaching loop in the prompts.** Try it on Spanish unit 2 and compare questions per step with today's 2–3.
3. **Course map data and tools** (`course_map_init`, `unit_start`, `unit_check_done`, migration from `active_plan`).
4. **Course map screen.**
5. **Memory:** unit nodes, unit seed boost, leaving the note out for weak matches; check with the recall benchmark.
6. **Reviews across units** at session start and in unit checks.

## Open question for you

1. **University courses:** should units follow the syllabus or Moodle sections when they exist, even where a
   different order would teach better?
