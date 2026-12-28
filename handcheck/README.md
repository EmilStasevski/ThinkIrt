# Grading hand check (4 people)

Checks by hand how often the automatic grading is wrong, for both the original grader and the fixed one (`gen/regrade.py`).
**Status: ready, nothing coded yet.** Steps for coding: [How to check a row](#how-to-check-a-row-step-by-step).

| Folder | Rows | Open |
|---|---|---|
| [`person1/`](person1/) | 275 | `check.html` in a browser |
| [`person2/`](person2/) | 274 | `check.html` in a browser |
| [`person3/`](person3/) | 273 | `check.html` in a browser |
| [`person4/`](person4/) | 273 | `check.html` in a browser |

Each folder has `check.html` (maths rendered, 1 / 0 / ? buttons, codes saved in the browser, **Download codes.csv** button),
`codes.xlsx` (the same rows for coding in Excel instead) and a short README. Do the *Sample* part first: it is blind, and the other two
parts reveal the automatic verdict. Expect about 2–3 hours each; most Disagreement rows take seconds.

**Cross check.** Every row of *Sample* (150), *Suspected misses* (94) and the 183 *Disagreements* that differ by more than formatting is
coded by two people, rotating over all six pairs (each pair shares ~71 rows). The 241 formatting-only Disagreements
(e.g. `\frac{1}{2}` vs `\dfrac{1}{2}`) are split, one person each. Nobody looks at another person's codes before both are done.

## How to check a row, step by step

You are not solving the maths problem. You only decide: **does the model's final answer mean the same as the gold answer?**
Your code tells us whether the automatic grader got that row right.

### What the fields mean

| Field | What it is | What to do with it |
|---|---|---|
| `problem` | The question the model was given. `[diagram]` marks a picture that was left out. | Context only. Read it when you need to know what kind of answer is asked for (a set? an interval? a point? units?). |
| `gold_answer` | The official correct answer from the dataset (MATH-500 or AIME). | Treat it as the truth. If you think the gold answer itself is wrong, still code against it and write `gold?` in the comment. |
| `final_text` | What the model wrote **after** its thinking: its visible answer. If the model ran out of thinking budget, this is the end of its text. `[...]` means text was left out. *Sample* shows the end of the text, *Suspected misses* the beginning. | Use it to find the model's **final answer** (below) and to see whether it changes its mind. |
| `all_boxes` | Every `\boxed{...}` in `final_text`, in the order written, each shown rendered and as source (grey). | Usually the final answer is here. Several boxes can together be one answer (e.g. `\boxed{3}, \boxed{5}`). |
| `model_answer` | *Disagreements only.* The answer the grader read (the last box) and **accepted as correct**, although its text differs from the gold answer. | Compare it with `gold_answer`. There is no `final_text` in this part. |
| `code` / `comment` | Your verdict, and a note if useful. | See step 4. |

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

   Write a comment whenever something is unusual: answer split over boxes, model changed its mind, gold looks wrong, rendering broken.

### What each part is for

- ***Sample*** (do first, blind): random answers of every kind. Do the full steps; don't guess what the grader decided.
- ***Disagreements***: the grader said **correct**, but the answer is written differently from the gold. Most are pure formatting and
  take seconds (code 1). Look out for a missing solution, a wrong order in a point, wrong interval brackets, a rounded decimal: those are 0.
- ***Suspected misses***: the grader said **wrong** (or could not read it), but it may be right, e.g. the answer is split over several boxes
  or written in an unusual notation. Find the final answer in `all_boxes` / `final_text` and compare.

### Examples

| gold_answer | Model's final answer | Code | Why |
|---|---|---|---|
| `\frac{1}{2}` | `\boxed{0.5}` | 1 | same number |
| `3, 5, 7` | `\boxed{3}, \boxed{5}, \boxed{7}` | 1 | one answer split over three boxes (comment: "three boxes") |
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
3. Settle those together and write the agreed codes into `resolutions.csv` (columns `check_id,code,note`). Run the script again.
4. It then prints the grader error rate for the old and the fixed grader. Target from the plan: 95 % upper bound ≤ 3 %.

## How the rows were chosen
- *Sample:* per model, 3 graded-correct and 5 graded-wrong answers for each of forced / finished (128), plus 22 of the 53 unparsed ones,
  at random (seed 2027). Wrong and unparsed answers are oversampled, so the score script also reweights to all 31,552 traces.
- *Disagreements:* every answer Math-Verify accepted although the text differs from the gold answer (6,175 traces, 424 distinct).
- *Suspected misses:* every answer the fixed grader newly accepts (255 traces), plus 6 traces that look right but are still rejected.
  Not a random sample, so it does not enter the error rate.

`key.csv` holds who codes what and the automatic verdicts: **don't open it before coding is finished.** Problem texts: MATH-500 (MIT licence),
AIME 2024 (HuggingFaceH4), AIME 2025/2026 (MathArena, CC BY-NC-SA 4.0). `gen/make_handcheck.py` rebuilds everything from the raw traces, which are not in the repository.
