# Grading hand check

Checks by hand how often the automatic grading (last `\boxed{}` + Math-Verify) is wrong. **Status: sheets ready, not coded yet.**

| File | What to do |
|---|---|
| `coder_A.xlsx` | Person A: tab *Sample* (150 rows) first, then *Disagreements* (424 distinct answers) and *Suspected misses* (45) |
| `coder_B.xlsx` | Person B: 30 of the same sample rows, coded alone |
| `key.csv` | Model, status and automatic verdict per row. **Do not open before the samples are coded** |

Fill in the yellow columns only: `1` = same as the gold answer, `0` = not, `?` = to discuss. The full rules are in each file's *Read me* tab.

Then run `uv run --with openpyxl python gen/score_handcheck.py`. It prints the error-rate posterior, the agreement between the
two coders (Cohen's kappa) and every grading error found. Target from the plan: 95 % upper bound of at most 3 %; above that, fix the grader and regrade.

**How the rows were chosen**
- *Sample:* per model, 3 graded-correct and 5 graded-wrong answers for each of forced / finished (128), plus 22 of the 53 unparsed ones, at random
  (seed 2027). Wrong and unparsed answers are oversampled, so the score script also reweights to all 31,552 traces.
- *Disagreements:* every answer Math-Verify accepted although the text differs from the gold answer (6,175 traces, 424 distinct; 183 differ by
  more than formatting). The opposite case, identical text but graded wrong, never occurs.
- *Suspected misses:* answers graded wrong or unreadable that a rule flags as probably right (180 traces), e.g. `\boxed{3}, \boxed{5}, \boxed{7}`,
  where only the last box was read. Not a random sample, so it does not enter the error rate.

AIME problem texts are linked instead of copied (the MathArena sets are CC BY-NC-SA 4.0). `gen/make_handcheck.py` builds the sheets from the raw traces,
which are not in the repository.
