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
