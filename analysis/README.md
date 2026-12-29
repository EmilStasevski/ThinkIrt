# Analysis (brms)

`data/acc.csv` (7,888 rows: model × item × budget, `k` of `n = 4` correct) and `data/len.csv` (31,552 traces, thinking tokens,
right-censored at the budget) are built by `gen/make_analysis.py` from the raw traces (plan §11). `k` uses the **fixed grader**
(`gen/regrade.py`), `k_old` the original grading; both are preliminary until the hand check is done.
`log_params_c` is the centred log10 of the active parameter count in `configs/models.csv` (approximate, from the model cards).

Models (plan §12; priors and formulas in `R/setup.R`):

| Name | What |
|---|---|
| `m0_acc` | binomial Rasch-type GLMM for accuracy |
| `m0_len` | censored Student-t model for log thinking length |
| `m1` | 2PL IRT (Bürkner's parameterisation) |
| `m2` | joint 2PL + censored length, correlated model and item effects (main model) |
| `m3` | m2 without censoring (sensitivity) |

One deviation from the plan: brms does not accept `constant(1)` on one SD inside a correlated block, so m1–m3 use the plan's fallback
(mean log-discrimination fixed at 0, model SD free with an `exponential(1)` prior).

**Setup (no sudo):**
```bash
mamba create -p ~/miniforge3/envs/brms -c conda-forge r-base=4.4 r-brms r-cmdstanr cmdstan r-arrow r-loo r-posterior r-dplyr r-tidyr r-readr r-ggplot2 r-bayesplot
mamba create -p ~/miniforge3/envs/tbb2020 -c conda-forge "tbb>=2020,<2021"   # conda-forge's rstan needs this TBB; R/run.sh preloads it
R/run.sh R/fit.R m1             # one model -> fits/m1.rds, results/brms/m1.txt
R/run.sh R/fit.R m2 0.2         # the plan's 20 % item subset
R/run_all.sh                    # everything, in order
```
Length models: the full `len` table (4 traces per cell) needed ~5 h for `m0_len` alone on 16 cores, so `R/run_all.sh` uses the plan's
fallback with `LEN_SAMPLES=1` (first trace per model × item × budget, 7,888 rows); `LEN_SAMPLES=4` restores everything.

Settings: 4 chains × 4 threads, 2,000 iterations, `adapt_delta = 0.9`, `init = 0`, seed 2027. Still to do: prior predictive checks,
`pp_check`, `priorsense`, grouped 10-fold CV.

## First raw results (20 Dec 2026, fixed grader, not hand-checked)

Summaries in [`results/brms/`](../results/brms/) (`<model>.txt` = fit + diagnostics, `<model>_report.txt` = abilities, budget gains,
P(model A abler than B)). **Preliminary:** convergence is not yet clean (max R-hat 1.02–1.04, some bulk ESS < 400, 75 divergences in m1),
mostly from the ~330 items every model always solves (item intercepts drift far into the ceiling). Longer chains or dropping/merging
ceiling items are the next step.

| | m0_acc | m1 (2PL) | m0_len (1 trace/cell) |
|---|---|---|---|
| Minutes (16 cores) | 2.3 | 7.2 | 33 |
| Ranking | gpt-oss ≈ Qwen3-14B ≈ Nemotron > 8B > 4B > OLMo > R1-Distill > 1.7B | same, gpt-oss first (P ≈ 0.9 vs 14B) | — |
| Key estimates | 8× budget: +3.5 logit; level: −4.6 / step | 8× budget +3.3, level −5.2; item log-discrimination SD 0.58 | level +0.82 log-tokens / step; Nemotron (−0.89) and gpt-oss (−0.44) think shortest, OLMo longest |

- Every model gains from 8× more thinking (P(gain ≤ 0) = 0); OLMo gains most, Qwen3-1.7B and R1-Distill least.
- Model size (active parameters) has no clear effect once models are in the model (coefficient ≈ 0 ± 0.8).
- Both accuracy models overpredict AIME at 2k (≈ 30 % implied vs 13 % observed): the budget effect should depend on difficulty,
  so a `hi_c × level_c` term is a candidate for the next version.
- Lowest discrimination in m1: `precalculus_768`, `precalculus_625`, `precalculus_742`, … — partly the same items the grading fix touched,
  so check them in the hand check.
- m2 (joint model) runs next, first on the 20 % item subset to time it.

## Update (29 Dec 2026): model iteration, model comparison, predictive checks

New: **m1b** = m1 + a `hi_c × level_c` term (the budget gain may grow with difficulty), the prior predictive check of m0_acc,
PSIS-LOO for m0_acc / m1 / m1b, and posterior predictive checks. Code: `R/figs.R` (figures into [`slides/fig/`](../slides/fig/)).

| | m0_acc | m1 (2PL) | m1b (2PL + budget × level) |
|---|---|---|---|
| Minutes | 2.3 | 7.2 | 5.4 |
| Divergences / max R-hat | 0 / 1.026 | 75 / 1.021 | 6 / 1.015 |
| elpd_loo (SE) | −3,488 (100) | −3,231 (87) | **−3,219 (86)** |
| Δelpd vs best (SE) | −269.3 (37.1) | −12.3 (6.5) | 0 |

- **Item discrimination (2PL) is clearly needed** (m0 → m1: +269 elpd). The budget × difficulty term adds a little more
  (≈ 2 SE): β(hi × level) = **1.19 [0.81, 1.56]**, i.e. 8× more thinking helps more on harder items, as the raw data suggest.
- In m1b the plain budget effect is 2.87 [1.43, 3.76] logits at level 3 and the level effect −4.82 per step; size still has no clear effect
  (0.13 [−1.52, 1.68]). Ranking unchanged: gpt-oss-20b > Nemotron ≈ Qwen3-14B > 8B > 4B > OLMo > R1-Distill > 1.7B;
  P(gpt-oss abler than Qwen3-14B) = 0.88. Full table: [`results/brms/m1b_report.txt`](../results/brms/m1b_report.txt).
- **Prior predictive check** (m0_acc, prior only): the implied share correct per cell covers [0, 1] with mass at 0 and 1, like the data;
  no prior–data conflict visible.
- **Posterior predictive check** by difficulty × budget ([`results/brms/ppc_level_budget.csv`](../results/brms/ppc_level_budget.csv)):
  all three models reproduce the observed shares on the fitted items (AIME at 2k: observed 12.6 %, m1b 13.0 % [12.2, 13.9]).
- **Caveats:** PSIS-LOO leaves out single model × item × budget cells; 0.2–1.7 % of cells have Pareto k > 0.7 (worst in m1), so
  the planned grouped 10-fold CV over items is still needed. Convergence is still not clean (bulk ESS < 400 for 32–76 item parameters,
  mostly ceiling items).
- These fits use the fixed automatic grader. The hand check is in progress (person 1 of 4 done, 29 Dec); the fits are rerun when it is complete.
