# Smoke test: timing report (9 Dec 2026)

## Server A (RTX 6000 Ada 48 GB, no sudo): Step 0
- RTX 6000 Ada 48 GB, CC 8.9, driver 595.71 / CUDA 13.2; 40 cores, 251 GB RAM.
- vLLM 0.35.0, torch 2.14.0+cu132, transformers 5.25.1 (lock file: `docs/vllm-lock.txt`).
- **Shared GPU**: other groups run long jobs on it (e.g. a 24B-model eval using ~20 GB at 100 % load for hours). Jobs go through a per-user GPU queue (`gpuq --mem 44G`);
  `gen/gpu_watch.sh` logs state changes to `logs/gpu_events.log` and every poll to `logs/gpu_usage.csv`.
- **Disk blocker**: `/` is 100 % full (1–2 GB free at 15:45). A second 1.8 TB NVMe (NTFS) is not mounted. Admin needed.

## Items
493 items (L1 43, L2–L5 90 each, AIME-old 60, AIME-26 30), seed 2027, sha256 `b6c89fe96db630c6ded5f0d38151ca3a807141c9bd120a8b659512c0994f7ab2`.

## S1/S2 results (42 items × 2 budgets × 4 samples; free GPU, `--gpu-mem 0.92`)
| Model | KV dtype | KV cache (tokens) | tok/s | Mean think 2k / 16k | Capped 2k / 16k | Acc 2k / 16k | Full design h (median / P90) |
|---|---|---|---|---|---|---|---|
| Qwen3-1.7B | auto | 358k | 1,167 | 1,869 / 7,316 * | 77 % / 17 % * | 57 % / 74 % * | 5.3 / 5.6 |
| Qwen3-8B | auto | 193k | 615 | 1,916 / 6,822 | 81 % / 15 % | 64 % / 84 % | 9.9 / 10.4 |
| Qwen3-8B | **fp8** | 359k | **1,025** (+67 %) | 1,910 / 6,526 | 80 % / 8 % | 62 % / 89 % | **6.0 / 6.3** |
| gpt-oss-20b (high) | auto | 611k | 2,592 | 1,490 / 6,688 | 58 % / 23 % | 65 % / 90 % | 2.3 / 2.5 |

\* from the shared-GPU run (719 tok/s; sharing cost ~40 % throughput). Every run had 0 % unparsed and 0 `no_think_end`.

- **Why it's slow:** decoding is limited by the KV cache, not by model size. Only ~10 sequences of 18k tokens fit for the 8B, so each step
  reads the weights for few sequences (960 GB/s ÷ 16 GB × ~10 ≈ 600 tok/s, which is what we measured). An FP8 KV cache doubles concurrency → **+67 %, keep it**
  (accuracy is unchanged within noise). Per the plan, use it for every model and say so in the report. Check gpt-oss supports it.
- **16k cap**: gpt-oss AIME 54 % capped, Qwen3-1.7B AIME-old 46 %: over the 30 % threshold on the hard items.

## Forecast, full design (493 items × 2 budgets × 4 samples), exclusive GPU
Measured: 1.7B, 8B, gpt-oss. The rest are estimated from KV size per token and weight size (marked ~).

| Model | auto KV (h) | fp8 KV (h) |
|---|---|---|
| Qwen3-1.7B | 5.3 | ~3.5 |
| Qwen3-4B | ~7 | ~4.5 |
| Qwen3-8B | 9.9 | 6.0 |
| Qwen3-14B (BF16: 30 GB of weights leaves ~4 concurrent sequences) | ~20–25 | ~12 |
| DeepSeek-R1-Distill-Qwen-7B (4 KV heads, small cache) | ~5–8 | ~4–6 |
| OLMo-3-7B-Think | ~6–12 | ~4–8 |
| gpt-oss-20b | 2.3 | 2.3 (test) |
| Nemotron-3-Nano-30B-A3B (hybrid Mamba) | ~2–4 | ~2–4 |
| **Core panel (8 models)** | **~60–75 h** | **~40–50 h** |
| Core panel, 3 samples | ~45–55 h | ~30–38 h |
| + Qwen3-32B-FP8 (~4 concurrent sequences) | +40 h or more | +25–30 h |

**Verdict:** go with FP8 KV and the core 8 models: ~40–50 GPU-hours, ≈ 2–3 days of exclusive GPU. Drop the dense 32B.
The 60 h budget holds only if the GPU is ours for long stretches between 18 Dec and 3 Jan, and the disk is fixed.

## Memory needed
- **GPU:** the whole card (≥ 44 GB free). Beside another 20 GB job, the 8B fit only ~4 sequences (> 4 h for the smoke run), and 14B, Nemotron and 32B don't load at all.
- **Disk:** core panel ~135 GB of weights (+33 GB for 32B, +65 GB reserves); outputs ~2 GB.
  Download → run → delete model by model needs ~45 GB at peak. Right now there are 1–2 GB.
