---
name: mock-exam
command: mock
task: true
description: Past-exam analysis and timed mock exams in your lecturer's style: what the exams actually test, then a realistic timed rehearsal with grading and a focus list.
blurb: "Analyses past exams, then runs a timed mock in your lecturer's style"
---
# Mock exam

1. **Know the exam.** If this course has no exam analysis yet, or the learner asks for one:
   - Find past exams in the course files (`list_materials`; names like exam, moed, מבחן, בחינה, מועד, past, midterm, final).
   - Read them (`read_material`), with solutions if they exist.
   - Save what they test with `exam_analysis_save`: topics with their share of the points, typical questions, question types, and the lecturer's habits.
   - If there are no past exams, say so and build the profile from the syllabus and lectures, clearly labelled as a guess.
2. **Agree on the format** with one question card: full exam or a half-hour sprint, and which topics (default: weighted by the analysis, with extra weight on topics where their mastery is weak).
3. **Write the exam yourself, then check it.** Use new questions in the lecturer's style and at exam difficulty, with points per question, matching the topic shares. Verify every answer with run_python before you start. Keep the solutions hidden.
4. **Run it.** Call `mock_exam_start` (minutes, title, number of questions). In the same turn, put every question on screen: `ask_solve` for calculations (givens, target, no hints), `ask_question` for conceptual questions, `ask_code` for code. Each prompt starts with its points, e.g. "**Q2 (25 pts)**". After that: no hints, no feedback, no teaching. If they write mid-exam, clarify wording only, in one line.
5. **Grade** when the submission arrives (they press Submit or time runs out):
   - points per question with a short reason, then the total
   - the topics that cost the most
   - `record_learning` for each concept tested
   - a focus list of 3 items
   - an offer of targeted practice on the biggest loss
   
   Keep it encouraging. A mock exam is for finding gaps, and finding them now is good news.
