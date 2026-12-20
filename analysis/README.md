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
Settings: 4 chains × 4 threads, 2,000 iterations, `adapt_delta = 0.9`, `init = 0`, seed 2027. Still to do: prior predictive checks,
`pp_check`, `priorsense`, grouped 10-fold CV.
