# ThinkIrt: speed–accuracy psychometrics of reasoning LLMs

*Applied Bayesian Data Analysis 2026/27, TU Dortmund: group project P1.*

**In one sentence:** we treat 8–10 open reasoning LLMs as test-takers, give them ~500 maths problems at two thinking
budgets, and fit a joint hierarchical model of correctness (2PL IRT) and thinking length (right-censored) in brms.
The question is **when extra thinking buys accuracy: for which models, and on which items.**

The LLMs are only the **subjects being measured**. Every analysis model is a Bayesian GLMM in brms/Stan, with explicit
priors and no defaults.

---

## Progress (29 Dec 2026)

| Stage | State |
|---|---|
| Data generation (31,552 traces) | done 13 Dec |
| Hand check of the grading ([`handcheck/`](handcheck/)) | person 1 of 4 done (275 rows; 23 coded wrong, with reasons); persons 2–4 open |
| brms fits ([`analysis/README.md`](analysis/README.md#update-29-dec-2026-model-iteration-model-comparison-predictive-checks)) | m0_acc, m1, **m1b** (budget × difficulty), m0_len, m2 on 20 % of items; prior and posterior predictive checks; PSIS-LOO |
| Slides ([`slides/main.tex`](slides/main.tex), upload the folder to Overleaf) | first draft, 13 slides + backup; figures from `R/figs.R` |
| Still to do | full m2 / m3, grouped 10-fold CV, prior sensitivity, calibration, budget decision, rerun after the hand check |

First results (fixed automatic grader, before the hand check):
- **Model comparison (PSIS-LOO):** 2PL with budget × difficulty (m1b) best; m1 −12.3 (SE 6.5); Rasch-type m0 −269 (SE 37).
  Item discrimination matters; the budget × difficulty term helps a little: β = 1.19 [0.81, 1.56] logit per level.
- **Every model gains from 8× more thinking**, most on hard items; OLMo gains most, Qwen3-1.7B and R1-Distill least.
- **Ranking:** gpt-oss-20b > Nemotron ≈ Qwen3-14B > Qwen3-8B > 4B > OLMo > R1-Distill > 1.7B; the top three are not clearly separated
  (P(gpt-oss abler than Qwen3-14B) = 0.88). Model size has no clear effect once the models are in the model.
- **Joint model (20 % of items):** easy items are fast, cor(easiness, thinking time) = −0.84 [−0.92, −0.74].

## Data status (13 Dec 2026): data generation finished for 8 models

All **31,552 traces** (8 models × 493 items × 2 budgets × 4 samples) were generated on 11–13 Dec 2026 on one RTX 6000 Ada 48 GB
in **29.8 GPU-hours** of generation (forecast: 40–50), with no gaps or duplicates.
Next: hand check of the grading by 4 people ([`handcheck/`](handcheck/)); first raw brms fits are in [`results/brms/`](results/brms/). Apertus 1.5 8B is planned as a ninth model.

| Model | KV cache | GPU-h | Accuracy, 2k → 16k budget | AIME only, 2k → 16k | AIME traces capped at 16k |
|---|---|---|---|---|---|
| Qwen3-1.7B | FP8 | 1.8 | 66.5 % → 80.8 % | 8.1 % → 35.3 % | 51.7 % |
| Qwen3-4B | FP8 | 2.8 | 70.2 % → 89.0 % | 11.4 % → 61.9 % | 40.8 % |
| Qwen3-8B | FP8 | 4.0 | 70.7 % → 90.0 % | 10.6 % → 65.0 % | 38.6 % |
| Qwen3-14B | FP8 | 7.5 | 72.4 % → 91.4 % | 14.2 % → 68.1 % | 33.3 % |
| DeepSeek-R1-Distill-Qwen-7B | **default** | 2.5 | 68.6 % → 84.6 % | 12.2 % → 43.6 % | 35.0 % |
| Olmo-3-7B-Think | FP8 | 7.9 | 63.7 % → 89.7 % | 9.7 % → 59.4 % | 51.1 % |
| gpt-oss-20b | FP8 | 1.2 | 74.2 % → 90.2 % | 20.0 % → 65.8 % | 64.2 % |
| NVIDIA-Nemotron-3-Nano-30B-A3B-FP8 | FP8 | 2.0 | 73.4 % → 90.1 % | 14.4 % → 61.9 % | 56.7 % |

Automatic grading (Math-Verify), **not yet hand-checked**; unparsed answers count as wrong (at most 0.2 %, except OLMo at 2k: 1.9 %).
By difficulty level: [`results/full/accuracy.csv`](results/full/accuracy.csv).

- **Extra thinking pays off mostly on hard items:** over all models, AIME goes from 13 % to 58 %, MATH level 1 from 95 % to 98 %.
- **Ceiling effect:** at 16k, every sample of every model is correct on 334 of the 493 items, so those items say little about model differences.
- **The 16k cap still bites on AIME** (last column), so modelling thinking length as right-censored matters.
- **No clear contamination signal:** accuracy at 16k is about the same on AIME 2026 and AIME 2024/25. With 30 new items this is weak evidence.

**Known limitations**
- **The table above uses the original automatic grading, which rejects some right answers.** A fixed grader (`gen/regrade.py`) accepts 255 more
  traces (0.8 %) and rejects none that were accepted. Accuracy rises by 0.1–1.1 points, and by 2.4 points for OLMo at 2k. 80 % of the changes
  sit on 8 items with several solutions or a vector as the answer. Before / after: [`results/regrade/`](results/regrade/).
  The fixed numbers replace the table once the hand check confirms them.
- **DeepSeek-R1-Distill ran with the default KV cache, the other seven with FP8.** With FP8 its first shard was garbage (0.5 % correct at
  16k, 44 % unparsed); the validation step stopped it, and the rerun with the default cache was normal. FP8 is the likely cause.
- **FP8 could cost some accuracy elsewhere.** On the 42 smoke-test items, Qwen3-8B and gpt-oss show no difference beyond noise, but
  Qwen3-1.7B scored 3.6 points lower at 2k (SE 1.6). The 4B, 14B, OLMo and Nemotron have no such comparison yet.

---

## Smoke test (9 Dec 2026)

The smoke test measured what generating all the data would cost on our GPU (RTX 6000 Ada 48 GB) before we committed to a design.
42 items (6 per stratum) × 2 budgets × 4 samples = 336 traces per model, run with the same `gen/gen.py` as the full run.
Full report: [`docs/smoke_report.md`](docs/smoke_report.md). Raw summaries: [`results/`](results/).

### Measured (whole GPU to ourselves)

| Model | KV cache | Throughput | Accuracy 2k → 16k budget | Full-design forecast, GPU-h (median / P90) |
|---|---|---|---|---|
| Qwen3-1.7B | auto | 1,167 tok/s | 57 % → 74 % | 5.3 / 5.6 |
| Qwen3-8B | auto | 615 tok/s | 64 % → 84 % | 9.9 / 10.4 |
| Qwen3-8B | **FP8** | **1,025 tok/s (+67 %)** | 62 % → 89 % | **6.0 / 6.3** |
| gpt-oss-20b (effort high) | auto | 2,592 tok/s | 65 % → 90 % | 2.3 / 2.5 |

- **The pipeline works end to end:** budget forcing, `</think>` and harmony splitting, `\boxed{}` extraction and Math-Verify grading.
  Every model had 0 % unparsed answers and 0 % missing end-of-thinking markers.
- **Decoding is limited by the KV cache, not by model size.** At 18k tokens per sequence only ~10 sequences fit for the 8B, so
  throughput ≈ 960 GB/s ÷ 16 GB × ~10 ≈ 600 tok/s, as measured. An **FP8 KV cache** doubles concurrency (+67 % throughput,
  accuracy unchanged within noise for the 8B). The full run used it for every model except R1-Distill (see above).
- **Sharing the GPU** with another group's job cost ~40 % of throughput (1.7B: 719 vs 1,167 tok/s). The full run needs the whole card.
- **The 16k cap is tight on hard items:** 46–54 % of AIME traces are capped for Qwen3-1.7B and gpt-oss (the plan's threshold is 30 %).

### Forecast made from the smoke test (493 items × 2 budgets × 4 samples = 3,944 traces per model)

| Panel | Default KV | FP8 KV |
|---|---|---|
| Core 8 models (Qwen3-1.7B/4B/8B/14B, R1-Distill-7B, OLMo-3-7B-Think, gpt-oss-20b, Nemotron-3-Nano) | ~60–75 GPU-h | **~40–50 GPU-h (≈ 2–3 days)** |
| Same, 3 samples instead of 4 | ~45–55 GPU-h | ~30–38 GPU-h |
| + Qwen3-32B-FP8 | +40 GPU-h or more | +25–30 GPU-h → dropped |

Three models are measured; the other five are extrapolated from their KV size per token and weight size.
**Verdict: go, with an FP8 KV cache and the core 8 models, no dense 32B.**

### Resources needed
- **GPU:** the whole 48 GB card (≥ 44 GB free). 14B (BF16), Nemotron-30B and 32B do not load beside another 20 GB job.
- **Disk:** ~135 GB of weights for the core panel (+33 GB for 32B, +65 GB for reserves); outputs ~2 GB.
  Downloading, running and deleting one model at a time needs ~45 GB at peak.

---

## Project design

### Items (the "test"): 493 problems, frozen in `data/items/items.parquet`
| Stratum | Source | Items |
|---|---|---|
| L1 | MATH-500 level 1 (all) | 43 |
| L2–L5 | MATH-500 levels 2–5, stratified by subject | 90 each = 360 |
| AIME-old | AIME 2024 + 2025 | 60 |
| AIME-26 | AIME 2026 (after most models' training cutoff → contamination contrast) | 30 |

Same prompt for every model: `{problem}\n\nPlease reason step by step, and put your final answer within \boxed{}.`
The items are built by `gen/make_items.py` (seed 2027).

### Test-takers (model panel)
The panel separates **scale** (the Qwen3 ladder 1.7B → 14B), **training recipe** (RL vs distillation vs fully open data:
DeepSeek-R1-Distill, OLMo-3-Think) and **architecture** (dense vs MoE vs hybrid Mamba: gpt-oss-20b, Nemotron-3-Nano).
Reserves: Phi-4-reasoning, Qwen3.6. Each model uses the sampling settings from its model card.

### Generation protocol (`gen/gen.py`)
- Thinking budgets of **2,048 and 16,384 tokens**, **4 independent samples** per model × item × budget.
- **Budget forcing** (s1-style): a trace still thinking at the budget gets `</think>` + `The final answer is $\boxed{` appended and
  is completed greedily. The model never sees its budget, so a 2k trace is the first 2k tokens of the trace it would otherwise
  have written. Thinking length can therefore be modelled as one natural length per trace, **right-censored** at the budget.
- vLLM offline inference with fixed seeds, prefix caching and sharding, which lets a crashed run resume.

### Analysis models (brms + CmdStan)
| Model | What it is |
|---|---|
| **M0** | Separate baselines: binomial Rasch-type GLMM for accuracy; censored Student-t model for log thinking length |
| **M1** | 2PL IRT for accuracy (item discrimination), using Bürkner's brms parameterisation |
| **M2 (main)** | Joint accuracy + censored-length model. Correlated model effects (ability × budget gain × verbosity) and item effects (easiness × discrimination × time-intensity), in the spirit of van der Linden's hierarchical speed–accuracy framework |
| **M3** | Sensitivity check: M2 without censoring |

Workflow: prior predictive checks → fits on a 20 % subset (pathfinder) → full NUTS fits (R-hat < 1.01, ESS > 400, `pp_check`,
`priorsense`) → **grouped 10-fold CV over items** (`loo::kfold_split_grouped`) to compare M0 / M1 / M2.

### Evaluation: the baselines to beat
- **Leaderboard practice** (mean accuracy ± CLT interval), which Bowyer et al. argue is unreliable for small benchmarks.
- **2PL IRT** as in Fluid Benchmarking.
- **LaRT** (joint accuracy + CoT length, fitted with EM).

Headline outputs:
- P(model A is abler than model B) for every pair.
- The per-model posterior effect of 8× more thinking (overthinking ⇔ ≤ 0).
- Correlations of easiness with time-intensity and of ability with verbosity.
- A decision-theoretic budget per difficulty level that maximises E[accuracy] − λ · E[tokens].
- Calibration of held-out predictions and stability of the rankings.
- Optional: simulation-based calibration (SBC) and a contamination check on AIME 2026.

### Timeline
| Date | Milestone |
|---|---|
| 16 Dec 2026 | Q&A / approval, with the smoke-test numbers |
| 11–13 Dec 2026 | Full run of the 8 core models (done, planned for 18 Dec) |
| 3 Jan 2027 | Data freeze (`acc.parquet`, `len.parquet`) |
| 10 Jan 2027 | Binding registration |
| 31 Jan 2027 | Slides due |
| 1–5 Feb 2027 | 12-minute presentation |
| 15 Mar 2027 | Report (10–15 pages) |

---

## Repository

```
gen/make_items.py      build the frozen item file from MATH-500 and AIME
gen/gen.py             generation with budget forcing, quick grading and timing (smoke test and full run)
gen/extrapolate.py     smoke-test measurements → GPU-hour forecast with a bootstrap interval
gen/run_smoke.sh       runs one model's smoke test (logs GPU state); run_s2_kvfp8.sh = the FP8-KV variant
gen/full_run.sh        full run: every model in configs/full_queue.txt, resumable by shard, stops a model that fails validation
gen/grab_gpu.sh        waits for the shared GPU to be free, then starts full_run.sh
gen/summarize_full.py  raw traces → results/full/ tables
gen/regrade.py         fixed grader, before / after tables in results/regrade/ (CPU only)
gen/make_handcheck.py  builds the hand check; gen/score_handcheck.py = agreement, conflicts and grader error rate
handcheck/person1..4/  grading hand check, one folder per person (check.html with rendered maths, codes.xlsx)
gen/make_analysis.py   raw traces → analysis/data/acc.csv, len.csv (plan §11); configs/models.csv = parameter counts
R/                     brms models M0–M3 (R/setup.R priors + formulas, R/fit.R one model, R/run_all.sh all); see analysis/README.md
results/brms/          raw model summaries and diagnostics
R/figs.R               slide figures (slides/fig/), PSIS-LOO comparison, prior and posterior predictive checks
slides/main.tex        presentation draft (beamer; upload slides/ to Overleaf)
configs/full_queue.txt models and their sampling settings
gen/gpu_watch.sh       watches the shared GPU and logs/notifies when it becomes free or busy
docs/smoke_report.md   full timing report
docs/vllm-lock.txt     pinned Python environment (vLLM 0.35.0, torch 2.14.0+cu132)
results/               full = full-run table and shard summaries; smoke-test summary JSONs (smoke = free GPU, s2_kvfp8 = FP8 KV, smoke_shared = shared GPU)
```

Reproduce the smoke test and the forecast:
```bash
uv venv ~/venvs/vllm --python 3.12 --seed --managed-python && source ~/venvs/vllm/bin/activate
uv pip install vllm --torch-backend=auto && uv pip install "math-verify[antlr4_13_2]" pandas pyarrow datasets huggingface_hub
python gen/make_items.py
python gen/gen.py --model Qwen/Qwen3-8B --smoke 42 --out runs/smoke --template-kwargs '{"enable_thinking": true}' --kv-cache-dtype fp8
python gen/extrapolate.py --smoke-dir runs/smoke --samples 4 --budgets 2048 16384 --gpu-hours 60
```

---

## Scientific sources

**Methods**
- Muennighoff et al. (2025). *s1: Simple test-time scaling* (budget forcing). https://arxiv.org/abs/2501.19393
- Bürkner, P.-C. (2021). *Bayesian Item Response Modeling in R with brms and Stan*. J. Stat. Softw. 100(5). https://doi.org/10.18637/jss.v100.i05
- Bürkner, P.-C. (2017). *brms: An R Package for Bayesian Multilevel Models Using Stan*. J. Stat. Softw. 80(1). https://doi.org/10.18637/jss.v080.i01
- Carpenter et al. (2017). *Stan: A Probabilistic Programming Language*. J. Stat. Softw. 76(1). https://doi.org/10.18637/jss.v076.i01
- van der Linden, W. J. (2007). *A hierarchical framework for modeling speed and accuracy on test items*. Psychometrika 72, 287–308. https://doi.org/10.1007/s11336-006-1478-z
- Vehtari, Gelman & Gabry (2017). *Practical Bayesian model evaluation using leave-one-out cross-validation and WAIC*. Stat. Comput. 27, 1413–1432. https://doi.org/10.1007/s11222-016-9696-4
- Talts et al. (2018). *Validating Bayesian Inference Algorithms with Simulation-Based Calibration*. https://arxiv.org/abs/1804.06788

**Baselines: statistics of LLM evaluation**
- Bowyer et al. (ICML 2025). *Position: Don't use the CLT in LLM evals with fewer than a few hundred datapoints*. https://arxiv.org/abs/2503.01747
- Hofmann et al. (COLM 2025). *Fluid Language Model Benchmarking*. https://arxiv.org/abs/2509.11106
- LaRT (2025). *Latency-Response Theory Model: Evaluating Large Language Models via Response Accuracy and Chain-of-Thought Length*. https://arxiv.org/abs/2512.07019
- HiBayES (2025). *HiBayES: A Hierarchical Bayesian Modeling Framework for AI Evaluation Statistics*. https://arxiv.org/abs/2505.05602

**Data**
- Hendrycks et al. (2021). *Measuring Mathematical Problem Solving With the MATH Dataset*. https://arxiv.org/abs/2103.03874
- Lightman et al. (2023). *Let's Verify Step by Step* (origin of the MATH-500 subset). https://arxiv.org/abs/2305.20050
- MATH-500: https://huggingface.co/datasets/HuggingFaceH4/MATH-500 · AIME 2024: https://huggingface.co/datasets/HuggingFaceH4/aime_2024
- AIME 2025 / 2026 (MathArena, CC BY-NC-SA 4.0): https://huggingface.co/datasets/MathArena/aime_2025 · https://huggingface.co/datasets/MathArena/aime_2026

**Software and models**
- Kwon et al. (2023). *Efficient Memory Management for LLM Serving with PagedAttention* (vLLM). https://arxiv.org/abs/2309.06180
- vLLM GPU installation: https://docs.vllm.ai/en/latest/getting_started/installation/gpu/
- Math-Verify: https://github.com/huggingface/Math-Verify
- OLMo 3 Think: https://huggingface.co/allenai/Olmo-3-7B-Think · Nemotron 3 Nano on vLLM: https://vllm.ai/blog/run-nvidia-nemotron-3-nano
