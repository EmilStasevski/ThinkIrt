# ThinkIrt: speed–accuracy psychometrics of reasoning LLMs

*Applied Bayesian Data Analysis 2026/27, TU Dortmund: group project P1.*

**In one sentence:** we treat 8–10 open reasoning LLMs as test-takers, give them ~500 maths problems at two thinking
budgets, and fit a joint hierarchical model of correctness (2PL IRT) and thinking length (right-censored) in brms.
The question is **when extra thinking buys accuracy: for which models, and on which items.**

The LLMs are only the **subjects being measured**. Every analysis model is a Bayesian GLMM in brms/Stan, with explicit
priors and no defaults.

---

## Status (9 Dec 2026): smoke test done, full run not started

The smoke test measures what generating all the data really costs on our GPU (RTX 6000 Ada 48 GB) before we commit to a design.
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
  accuracy unchanged within noise). We will use it for every model.
- **Sharing the GPU** with another group's job cost ~40 % of throughput (1.7B: 719 vs 1,167 tok/s). The full run needs the whole card.
- **The 16k cap is tight on hard items:** 46–54 % of AIME traces are capped for Qwen3-1.7B and gpt-oss (the plan's threshold is 30 %).

### Estimated full run (493 items × 2 budgets × 4 samples ≈ 40,000 traces)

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
- **Open blocker:** the server disk is full. The remaining smoke tests and the full run wait for more disk space.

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
| 18 Dec 2026 | Design freeze; full run starts |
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
gen/gpu_watch.sh       watches the shared GPU and logs/notifies when it becomes free or busy
docs/smoke_report.md   full timing report
docs/vllm-lock.txt     pinned Python environment (vLLM 0.35.0, torch 2.14.0+cu132)
results/               smoke-test summary JSONs (smoke = free GPU, s2_kvfp8 = FP8 KV, smoke_shared = shared GPU)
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
