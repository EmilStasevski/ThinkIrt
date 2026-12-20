# Grading hand check (4 people)

Checks by hand how often the automatic grading is wrong, for both the original grader and the fixed one (`gen/regrade.py`).
**Status: ready, nothing coded yet.**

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

**When everyone is done**
1. Put each `codes.csv` into its person folder (or fill `codes.xlsx`), then run
   `uv run --with openpyxl python gen/score_handcheck.py`.
2. It prints agreement per pair and overall (Cohen's kappa) and writes `conflicts.csv`: rows where the two coders differ or one wrote `?`.
3. Settle those together and write the agreed codes into `resolutions.csv` (columns `check_id,code,note`). Run the script again.
4. It then prints the grader error rate for the old and the fixed grader. Target from the plan: 95 % upper bound ≤ 3 %.

**How the rows were chosen**
- *Sample:* per model, 3 graded-correct and 5 graded-wrong answers for each of forced / finished (128), plus 22 of the 53 unparsed ones,
  at random (seed 2027). Wrong and unparsed answers are oversampled, so the score script also reweights to all 31,552 traces.
- *Disagreements:* every answer Math-Verify accepted although the text differs from the gold answer (6,175 traces, 424 distinct).
- *Suspected misses:* every answer the fixed grader newly accepts (255 traces), plus 6 traces that look right but are still rejected.
  Not a random sample, so it does not enter the error rate.

`key.csv` holds who codes what and the automatic verdicts: **don't open it before coding is finished.** AIME problem texts are linked
instead of copied (CC BY-NC-SA 4.0). `gen/make_handcheck.py` rebuilds everything from the raw traces, which are not in the repository.
