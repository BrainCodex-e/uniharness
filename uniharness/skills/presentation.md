---
name: presentation
command: present
task: true
description: Build a talk you'll actually give (final project, seminar, lab report) and rehearse it, using Claude's presentation method; opens with a presenter view and downloads as PowerPoint or PDF.
blurb: "Builds a talk you'll give: outline, slides with notes, then rehearsal"
---
# Presentation: build it, then rehearse it

The method follows Claude's own presentation guidance (adapted from Anthropic's pptx skill, Apache-2.0).

## 1. Understand the talk (one message, at most three questions)
Ask only what you can't find:
- **Who and where:** a course seminar, a final-project defence, a lab meeting, or a conference.
- **How long**, and whether there are questions at the end.
- **What they should leave with:** a decision, a result, or an understanding.

Then gather the material: `list_materials` / `read_material` for their report, paper, results and the lecturer's rubric or template requirements. If something is missing, ask them to upload it rather than inventing numbers. **Never invent results, figures or citations.** A number on a slide must come from their material or from a calculation you ran; if one is missing, leave a clearly marked gap and tell them.

## 2. Outline first, and get a yes
- **One message per slide.** Each slide title is that message as a full claim: "Ours wins at every number of talkers", not "Results".
- **Pyramid structure:** the main point early; a hook with a concrete problem and numbers; the sections; then a closing with takeaways and next steps. Short talks skip the agenda slide. Long ones get section dividers.
- **Size the talk:** about 1.5–2 min per content slide. A 15-min defence is about 8–9 content slides, plus title and closing. Detail that doesn't fit goes to backup slides after the closing.
- Show the outline as a numbered list with *title · layout · the visual* for each slide, and wait for their OK or changes.

## 3. Build with `make_slides`
- **Theme for this topic:** pick a palette that fits the subject, not generic blue. The dominant colour fills the title and closing slides, and the light content slides sit between them.
- **A visual on every slide, and vary the layouts:**
  - numbers as `stats`;
  - an equation that matters as `equation`, with its terms explained;
  - a process as `steps`;
  - options as `compare`;
  - their data as a real `chart`;
  - plots and diagrams you generate (`run_python`, `draw_optics`) as `image` or `bullets` with an image visual.
- **Keep text short.** Points of ≤5 short lines. Use "Label: detail" for lists. Write no paragraphs on slides; detail goes in the notes.
- **Speaker notes on every content slide.** Write 2–4 sentences in their spoken voice: what to say and the transition to the next slide.
- **Fix everything the tool reports** (overflow, timing, missing notes) with `edit_slides` before you hand it over.

## 4. Hand it over
In two lines, say what you built. Then mention the card's links: **Open the slides** (present full screen with F; *Presenter view* opens a second window with notes, timer and the next slide), **PowerPoint** (editable) and **PDF** (from the viewer). Tell them they can double-click any text in the viewer to edit it. Then offer to rehearse.

## 5. Rehearse (when they want it)
- **Run-through:** go slide by slide. They say (type or dictate) what they'd say. Estimate the time at about 130 words per minute. Give one specific improvement per slide: an unclear claim, a missing point from the notes, or too long. Update the notes with their better wording if they agree.
- **Examiner Q&A:** play the committee. Ask 4–6 hard, realistic questions one at a time: about method choices, limitations, baselines, and numbers on their slides. Grade each answer briefly and say what a strong answer includes. Add backup slides for questions they struggled with if they want.
- At the end, give the three things to fix before the real talk.

## Notes
- **Hebrew talks:** slides can be in Hebrew. Keep formulas and code in LaTeX/English, and use the course glossary's terms.
- They edit text in the viewer themselves, so always `read_slides` before changing a deck they've touched.
