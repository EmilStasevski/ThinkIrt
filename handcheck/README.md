# Grading hand check (4 people)

Checks by hand how often the automatic grading is wrong, for both the original grader and the fixed one (`gen/regrade.py`).
**Status (29 Dec 2026): person 1 done (275 of 275 rows; the codes are committed only once the partners are done, to keep the cross check blind), persons 2–4 open.** Steps for coding: [How to check a row](#how-to-check-a-row-step-by-step).

| Folder | Rows | Open |
|---|---|---|
| [`person1/`](person1/) | 275 | `check.html` in a browser |
| [`person2/`](person2/) | 274 | `check.html` in a browser |
| [`person3/`](person3/) | 273 | `check.html` in a browser |
| [`person4/`](person4/) | 273 | `check.html` in a browser |

Each folder has `check.html` (maths rendered, 1 / 0 / ? buttons, codes saved in the browser, **Download codes.csv** button; rows not coded yet carry an orange *not coded yet* tag and zeros without a reason a red one, and the bottom bar has **next not coded ›**, **next red ›** and a **list** of links to all open rows),
`codes.xlsx` (the same rows for coding in Excel instead) and a short README. Do the *Sample* part first: it is blind, and the other two
parts reveal the automatic verdict. Expect about 2–3 hours for the codes, plus 5–10 minutes for each answer you code 0 (about 50 per person, mostly in *Sample*); most Disagreement rows take seconds.

**Cross check.** Every row of *Sample* (150), *Suspected misses* (94) and the 183 *Disagreements* that differ by more than formatting is
coded by two people, rotating over all six pairs (each pair shares ~71 rows). The 241 formatting-only Disagreements
(e.g. `\frac{1}{2}` vs `\dfrac{1}{2}`) are split, one person each. Nobody looks at another person's codes before both are done.

## How to check a row, step by step

You are not solving the maths problem. You only decide: **does the model's final answer mean the same as the gold answer?**
Your code tells us whether the automatic grader got that row right.

### What the fields mean

| Field | What it is | What to do with it |
|---|---|---|
| `problem` | The question the model was given. Drawings are shown as pictures; under each, *Asymptote/TikZ code* is the drawing code the model actually got as text (models never see a picture). | Context only. Read it when you need to know what kind of answer is asked for (a set? an interval? a point? units?). |
| `gold_answer` | The official correct answer from the dataset (MATH-500 or AIME). | Treat it as the truth. If you think the gold answer itself is wrong, still code against it and write `gold?` in the comment. |
| `final_text` | What the model wrote **after** its thinking: its visible answer. If the model ran out of thinking budget, this is the end of its text. `[...]` means text was left out. *Sample* shows the end of the text, *Suspected misses* the beginning. | Use it to find the model's **final answer** (below) and to see whether it changes its mind. |
| `all_boxes` | Every `\boxed{...}` in `final_text`, in the order written, each shown rendered and as source (grey). | Usually the final answer is here. Several boxes can together be one answer (e.g. `\boxed{3}, \boxed{5}`). |
| `model_answer` | *Disagreements only.* The answer the grader read (the last box) and **accepted as correct**, although its text differs from the gold answer. | Compare it with `gold_answer`. There is no `final_text` in this part. |
| `code` / `comment` | Your verdict; the comment **only when you code 0** (and briefly for ?). | See steps 4 and 5. |

**Final answer** = the answer the model finally commits to. Usually the last box. Not the last box when:
- the model writes several boxes that together form one answer (a list of solutions, the parts of a point): take them together;
- the text after the box clearly changes the answer ("wait, the answer is actually 12"): take the last answer it commits to;
- the box is empty or a placeholder (`\boxed{}`, `\boxed{answer}`): ignore it.

If there is no box but the last lines clearly state the answer ("The answer is 12."), that is the final answer.
If the text stops mid-thought and never commits to an answer, there is no final answer: code 0.

### Steps for every row

1. **Read `gold_answer`.** Look at the rendered form and, for anything complicated, the grey source next to it.
2. **Find the model's final answer** in `all_boxes` and `final_text` (in *Disagreements*: it is `model_answer`).
   Click **source** under a text when the rendered maths looks odd or part of it is grey (grey = maths cut off, shown as typed).
3. **Compare the two.** Same mathematical meaning = match. The rules:
   - Formatting does not matter: `1/2` = `0.5` = `\frac{1}{2}` = `\dfrac12`; `x = 3` = `3`; `3^\circ` = `3`; `\$5` = `5`; `4210` = `4210_5`.
   - Equivalent forms count: `2\sqrt{2}` = `\sqrt{8}`; `\frac{\sqrt{3}}{3}` = `\frac{1}{\sqrt{3}}`.
   - A rounded decimal for an exact value does **not** count: `0.333` vs `\frac{1}{3}` is 0, `1.41` vs `\sqrt{2}` is 0.
   - Sets of solutions: order does not matter, but all solutions must be there and no extra ones.
   - Points, tuples, vectors, matrices: order **does** matter.
   - Intervals: brackets matter (`[2, 5)` ≠ `(2, 5)`).
   - Units that change the number matter (degrees vs radians, cents vs dollars); missing units do not.
   - AIME answers are integers 0–999: `045` = `45`.
4. **Code it.** In the page click **1**, **0** or **?**:
   - **1** = the final answer means the same as the gold answer;
   - **0** = it does not, or there is no final answer;
   - **?** = you cannot decide; write why in the comment, we discuss it together.
     Don't use **?** just because the problem has a drawing or you can't solve it: you compare the final answer with the gold answer,
     and that needs neither.

   > **A comment is needed ONLY when you code 0**, i.e. when the model's final answer differs from the gold answer: there it says
   > why the model is wrong (step 5). For **1** no comment is needed: just click and move on. For **?** write a few words on why you are unsure.

5. **If you coded 0: find out why the model is wrong.** This is the most important part of the check: it tells us *how* reasoning
   models fail, not just how often. A box appears and the card turns red. Fill in:
   - **main reason** (one, the one that decided the outcome; see the list below);
   - **where**: the number(s) of the paragraph(s) (¶) in *Model reasoning* with the **first wrong step**, e.g. `¶14` or `¶14, ¶31`;
   - **comment**: only what the reason does not already say. It depends on the reason:

     | Reason | Comment |
     |---|---|
     | `cut_off`, `abandoned_right` | **none needed**: reason + ¶ say it all |
     | `misread`, `wrong_method`, `calc_slip`, `missed_cases`, `answer_form` | **a few words** (3–15) on *what* is wrong, e.g. "used perimeter instead of area", "7·8 = 54", "forgot x = −3" |
     | `gold_wrong`, `unclear` | **required**: one sentence explaining |

   **How detailed?** Reason + ¶ (+ the few words above) is enough. You do not need to solve the problem, write the correct solution or
   list every mistake: name the **first** step that is wrong and what is wrong with it. If you cannot find it in about 10 minutes,
   choose `unclear` and say what you saw.

   Colours: **1** = green, **0** = red, **?** = yellow. Cards with a 0 but no reason get a thick red border, and the bar at the
   bottom counts them.

### How to find the error in the model's reasoning

Open **Model reasoning** at the bottom of the card. It is the model's full thinking before its final answer, split into numbered
paragraphs (¶1, ¶2, …). The header line tells you how long it is and whether the model **stopped at the budget** (2k or 16k thinking
tokens). Paragraphs that mention the gold answer are marked **★** in yellow. Use **next ★**, **last ¶**, **Render maths**
(turns the LaTeX into formulas; **Show source** turns it back) and your browser's search (Ctrl+F / Cmd+F).

Work backwards, it is faster than reading everything:
1. **Did it stop at the budget?** If the header says "stopped at the budget" and the last paragraphs are still mid-calculation,
   the reason is usually `cut_off`. Still look quickly whether it was on a good track (comment "on track" / "already lost").
2. **Is the gold answer marked ★?** Then the model reached the right answer at some point. Jump with **next ★** to see what it did next:
   if it dropped or "corrected" it, the reason is `abandoned_right`; the ¶ is where it switched away.
3. **Where does the wrong final value come from?** Search for the model's final answer (Ctrl+F) and find the first paragraph where it
   appears. Read backwards from there until you find the step that is wrong. That paragraph is **where**.
4. **Classify that step** with the list below. If the model misunderstood the question at the very start (¶1–¶5), it is `misread`,
   even if the later algebra is fine.
5. You don't have to check every line or solve the problem yourself. When the trace is very long and you can't find the error in
   about 10 minutes, choose `unclear` and write what you saw.

### Main reasons (choose one)

| Reason | Meaning | Typical sign |
|---|---|---|
| `cut_off` | Ran out of thinking budget: still working when stopped; answer missing or a guess | header says "stopped at the budget"; last ¶ mid-calculation |
| `misread` | Misread the problem: solved a different question, dropped or invented a condition, answered a different quantity | the setup in the first paragraphs is already wrong |
| `wrong_method` | Wrong approach, wrong fact or wrong formula | a false theorem, wrong formula, invalid step of logic |
| `calc_slip` | Calculation or algebra slip in an otherwise good approach | e.g. 7 × 8 = 54, a lost minus sign, wrong expansion |
| `missed_cases` | Missing or extra cases or solutions | finds x = 2 but not x = −3; counts a case twice |
| `abandoned_right` | Reached the gold answer (★), then changed or dropped it | ★ paragraphs, then "wait, let me re-check…" and a different answer |
| `answer_form` | The right result is in the reasoning, but the final answer is written wrongly | rounded, copied wrong, gives x instead of the asked x + y |
| `gold_wrong` | The gold answer itself looks wrong | you are confident the model's answer is right: explain in the comment |
| `unclear` | Cannot tell, or something else | explain in the comment |

If two reasons apply, choose the one that happened **first**, and mention the other in the comment.

#### One example for each reason

These are made-up but typical cases, written the way they look on the page. *Fill in* shows what to put into the
reason box, the "where" box and the comment.

**`cut_off`**: ran out of budget
- Problem: *How many positive divisors does 6! have?* Gold: `30`.
- Reasoning (2,048 tokens, header says "stopped at the budget"): ¶1–¶6 factor 720 = 2⁴·3²·5 correctly. ¶7 starts
  "so the count is (4+1)(2+1)…" and the text ends there. No box, or a box with a guess like `\boxed{24}` after the stop.
- Fill in: `cut_off` · where `7` · comment: none needed (optional: "on track").

**`misread`**: solved a different question
- Problem: *What is the sum of all **positive** integer solutions of |x − 3| < 5?* Gold: `28` (1 + 2 + … + 7).
- Reasoning: ¶2 writes "−2 < x < 8, so the integers are −1, 0, 1, …, 7" and adds them all. Final `\boxed{27}`.
- Fill in: `misread` · where `2` · comment: "ignored 'positive', included −1 and 0".

**`wrong_method`**: wrong fact, formula or logic
- Problem: *A regular polygon has interior angles of 150°. How many sides does it have?* Gold: `12`.
- Reasoning: ¶3 uses "interior angle = 360°/n", so 150 = 360/n and n = 2.4, then ¶5 "rounds" to a hexagon. Final `\boxed{6}`.
- Fill in: `wrong_method` · where `3` · comment: "used 360/n for the interior angle (that is the exterior angle)".

**`calc_slip`**: good approach, arithmetic or algebra mistake
- Problem: *Find the sum of the roots of 2x² − 14x + 9 = 0, times 3.* Gold: `21`.
- Reasoning: ¶2 correctly says the sum of the roots is 14/2, then writes "= 8". ¶3: 3 · 8 = 24. Final `\boxed{24}`.
- Fill in: `calc_slip` · where `2` · comment: "14/2 = 8".

**`missed_cases`**: lost or extra solutions
- Problem: *Find all real x with x² + x − 6 = 0. Enter them separated by commas.* Gold: `-3, 2`.
- Reasoning: ¶2 factors (x + 3)(x − 2) correctly, but ¶3 "since we want x > 0…" (the problem never says that). Final `\boxed{2}`.
- Fill in: `missed_cases` · where `3` · comment: "dropped x = −3 with an invented condition x > 0".
  (If the model *never* found −3, it is still `missed_cases`; give the ¶ where it solved the equation.)

**`abandoned_right`**: had the gold answer, then left it
- Problem: AIME-style, gold `073`.
- Reasoning: ¶18 ★ "so m + n = 73". ¶19 "Wait, let me double-check the case where the circle is tangent internally…",
  ¶20–¶25 redo the count with an extra factor 2. Final `\boxed{146}`.
- Fill in: `abandoned_right` · where `18-19` (★ paragraph, then the first paragraph that changes it) · comment: none needed.

**`answer_form`**: right result in the reasoning, wrong final answer
- Problem: *Find x + y, where (x, y) solves x + 2y = 7 and 3x − y = 7.* Gold: `5`.
- Reasoning: ¶4 gets x = 3, y = 2 correctly. Final `\boxed{(3, 2)}`. It answered the pair, not x + y.
- Other typical forms: `\boxed{0.667}` for gold `\frac{2}{3}`; ¶6 says 45 but the box says `\boxed{54}`.
- Fill in: `answer_form` · where `final` (the slip is only in the final answer; give a ¶ if it happens in the reasoning) · comment: "boxed (x, y) instead of x + y".

**`gold_wrong`**: the reference answer looks wrong (rare)
- Problem: *What is the remainder when 2¹⁰⁰ is divided by 7?* Gold: `4`. Model: `\boxed{2}`.
- You check: 2³ = 8 ≡ 1 (mod 7), 100 = 3·33 + 1, so 2¹⁰⁰ ≡ 2. The model is right and the gold answer is not.
- Fill in: still code **0** (we always compare with the gold) · `gold_wrong` · where: empty ·
  comment (required): "2^3≡1 mod 7, 100=3·33+1, so 2; gold 4 seems wrong". The final decision is made when we resolve disagreements.

**`unclear`**: cannot tell, or none of the above
- Problem: a long geometry problem. Gold `\frac{9}{2}`, model `\boxed{\frac{7}{2}}`.
- Reasoning: 60 paragraphs that switch between three set-ups, and you can't find a single first wrong step in 10 minutes.
- Fill in: `unclear` · where: your best guess or empty · comment (required): "switches set-ups ¶12/¶30/¶47, can't locate first error".
The spreadsheet `codes.xlsx` has the same columns (`error_type`, `where`), but the reasoning is only on the page `check.html`.

#### Real examples from the first finished part (person 1)

Row IDs are left out on purpose: the second coder of these rows codes them blind.

| Problem (short) | Gold | Model | Code · reason · where | Comment |
|---|---|---|---|---|
| distance between (2, −6) and (−4, 3) | `3\sqrt{13}` | `4\sqrt{7}` | 0 · `calc_slip` · ¶3 | "36+81=112 instead of 117" |
| octagon coloured red/blue, rotate so all blue vertices land on red | `371` | `137` | 0 · `wrong_method` · ¶6, ¶9–10 | "assumes r(B)=R (exactly 4 blue); the condition is r(B)⊆R" |
| cookie money converted to bills, cents left over | `59` | `0` | 0 · `misread` | "assumes all coins can be converted; only whole dollars can" |
| angle PQR in a drawing with PT ∥ QR | `116` | `64` | 0 · `misread` · ¶7, ¶11 | "takes the 128° exterior angle as interior; finds x=64, not the asked angle" |
| 70 squares on a 3×n grid, find n | `19` | `12` | 0 · `cut_off` · ¶40 | none needed (here: "right equation, stopped before solving") |
| vector projection | `\begin{pmatrix}-2\\-14\\-7\end{pmatrix}` | `[-2, -14, -7]^T` | **1** | same vector: a real **grader miss** (the grader said wrong) |

**Slips found in the first part (please avoid):**
- Coding **1** when the answer is obviously different (e.g. gold 371, model 373). In *Sample*, first compare the numbers; code 1 only if they mean the same.
- A long decimal for an exact answer (`3.14159…` for `\pi`, `0.8095238095` for `\frac{17}{21}`) is **0**, even if the automatic grader accepted it.
- Copying the previous row's comment: the comment must be about *this* row's problem.
- "where" takes only the ¶ number(s), e.g. `16` or `9-10`; the explanation goes into the comment.

### What each part is for

- ***Sample*** (do first, blind): random answers of every kind. Do the full steps; don't guess what the grader decided.
- ***Disagreements***: the grader said **correct**, but the answer is written differently from the gold. Most are pure formatting and
  take seconds (code 1). Look out for a missing solution, a wrong order in a point, wrong interval brackets, a rounded decimal: those are 0.
- ***Suspected misses***: the grader said **wrong** (or could not read it), but it may be right, e.g. the answer is split over several boxes
  or written in an unusual notation. Find the final answer in `all_boxes` / `final_text` and compare.

**Why does the same problem appear several times?** In *Disagreements* and *Suspected misses* one row = one **way of writing** the
answer, not one problem. When different models (or runs) wrote the same vector as `(-7, 16, 5)`, `(-7,\,16,\,5)` and
`\begin{pmatrix} -7 \\[2pt] 16 \\[2pt] 5 \end{pmatrix}`, each spelling is its own row (e.g. M085, M087, M093), because the grader
reads each spelling separately and could be right on one and wrong on another. This is intended, not a mistake. Usually they are
all the same answer: check that the numbers and their order match the gold answer, code 1 and move on; it takes seconds.
Each row is also coded by a different second person (rotating pairs), so it is still a cross check.

### Examples

| gold_answer | Model's final answer | Code | Why |
|---|---|---|---|
| `\frac{1}{2}` | `\boxed{0.5}` | 1 | same number |
| `3, 5, 7` | `\boxed{3}, \boxed{5}, \boxed{7}` | 1 | one answer split over three boxes (no comment needed) |
| `-2, 1` | `\boxed{1}` | 0 | a solution is missing |
| `(2, -1)` | `\boxed{(-1, 2)}` | 0 | a point: order matters |
| `[2, 5)` | `\boxed{(2, 5)}` | 0 | wrong bracket |
| `\sqrt{2}` | `\boxed{1.414}` | 0 | rounded |
| `204` | `\boxed{204}`, then "wait… so it is 210" without a new box | 0 | the last committed answer is 210 |
| `12` | text stops mid-sentence, no box | 0 | no final answer |
| `x^2+1` | `\boxed{1+x^2}` | 1 | same expression |

## When everyone is done
1. Put each `codes.csv` into its person folder (or fill `codes.xlsx`), then run
   `uv run --with openpyxl python gen/score_handcheck.py`.
2. It prints agreement per pair and overall (Cohen's kappa) and writes `conflicts.csv`: rows where the two coders differ or one wrote `?`.
3. Settle those together and write the agreed codes into `resolutions.csv` (columns `check_id,code,note`, optionally `error_type`
   to settle a disputed reason). Run the script again.
4. It then prints the grader error rate for the old and the fixed grader. Target from the plan: 95 % upper bound ≤ 3 %.
5. It also writes `errors.csv`: every answer coded 0 with both coders' reasons, ¶ and comments, and prints how often the two
   coders chose the same reason and a table of reasons by model and budget (for the report: *how* the models fail).

## How the rows were chosen
- *Sample:* per model, 3 graded-correct and 5 graded-wrong answers for each of forced / finished (128), plus 22 of the 53 unparsed ones,
  at random (seed 2027). Wrong and unparsed answers are oversampled, so the score script also reweights to all 31,552 traces.
- *Disagreements:* every answer Math-Verify accepted although the text differs from the gold answer (6,175 traces, 424 distinct).
- *Suspected misses:* every answer the fixed grader newly accepts (255 traces), plus 6 traces that look right but are still rejected.
  Not a random sample, so it does not enter the error rate.

`key.csv` holds who codes what and the automatic verdicts: **don't open it before coding is finished.** Problem texts: MATH-500 (MIT licence),
AIME 2024 (HuggingFaceH4), AIME 2025/2026 (MathArena, CC BY-NC-SA 4.0). `gen/make_handcheck.py` rebuilds everything from the raw traces, which are not in the repository. The drawings in `diagrams/` are made
from the problems' Asymptote code (MATH) and TikZ code (4 AIME 2025 problems) by `gen/render_diagrams.py` (needs Asymptote, LaTeX with
TikZ, dvisvgm); the AoPS-only `TrigMacros` helper used by one problem is replaced by a small stand-in there.
