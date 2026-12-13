#!/usr/bin/env python3
"""Generate reasoning traces under a thinking budget, grade them roughly, and time the run.

The smoke test and the full run use this same script; only the item selection differs.

  Smoke test:   python gen/gen.py --model Qwen/Qwen3-8B --smoke 40 --out runs/smoke
  Full shard:   python gen/gen.py --model Qwen/Qwen3-8B --shard 0/10 --out runs/full

Budget forcing: phase 1 samples with max_tokens = budget. A sample that is still
thinking when the budget runs out gets the end-of-thinking marker plus an answer
prefix appended and is completed greedily in phase 2 (s1-style budget forcing).
A sample that finished thinking but was cut off mid-answer is continued in phase 2.

Outputs in <out>/<model-slug>/:
  samples_<tag>.jsonl   one line per sample (item, budget, tokens, status, answer, correct)
  summary_<tag>.json    timings, token counts, throughput, rates; read by extrapolate.py
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import random
import re
import subprocess
import time
import zlib
from pathlib import Path

import pandas as pd

PROMPT = ("{problem}\n\nPlease reason step by step, "
          "and put your final answer within \\boxed{{}}.")

# Marker that ends the thinking part, and the text appended when the budget runs out.
# Check both against every model's chat template in step S0 before trusting them.
STYLES = {
    "think": {
        "end": "</think>",
        "force": "\n</think>\n\nThe final answer is $\\boxed{",
    },
    "harmony": {  # gpt-oss: reasoning lives in the analysis channel
        "end": "<|channel|>final",
        "force": "<|end|><|start|>assistant<|channel|>final<|message|>The final answer is $\\boxed{",
    },
}
FORCE_MAX_TOKENS = 48     # forced answer: just the boxed expression
ANSWER_MAX_TOKENS = 1024  # finishing an answer that the budget cut off


def last_boxed(text: str) -> str | None:
    """Content of the last \\boxed{...}, with nested braces; None if absent."""
    i = text.rfind("\\boxed{")
    if i < 0:
        return None
    j, depth = i + len("\\boxed{"), 1
    out = []
    while j < len(text) and depth:
        c = text[j]
        depth += (c == "{") - (c == "}")
        if depth:
            out.append(c)
        j += 1
    return "".join(out) if depth == 0 else "".join(out).strip() or None


def grade(answer: str | None, gold: str) -> int | None:
    """1/0 via Math-Verify; None when the answer could not be parsed."""
    if answer is None:
        return None
    try:
        from math_verify import parse, verify
        g, a = parse(f"${gold}$"), parse(f"${answer}$")
        if not a:
            return None
        return int(bool(verify(g, a)))
    except Exception:
        return int(answer.strip() == str(gold).strip())


def select_items(items: pd.DataFrame, smoke: int | None, shard: str | None, seed: int) -> tuple[pd.DataFrame, str]:
    items = items.sort_values("item_id").reset_index(drop=True)
    if smoke:
        strata = sorted(items["stratum"].unique())
        per = math.ceil(smoke / len(strata))
        rng = random.Random(seed)  # same seed => same items for every model
        picks = []
        for s in strata:
            ids = items.loc[items["stratum"] == s, "item_id"].tolist()
            picks += rng.sample(ids, min(per, len(ids)))
        return items[items["item_id"].isin(picks)], f"smoke{smoke}"
    if shard:
        k, n = map(int, shard.split("/"))
        return items.iloc[k::n], f"shard{k:02d}of{n:02d}"
    return items, "all"


def gpu_info() -> dict:
    try:
        q = "name,driver_version,memory.total,memory.used"
        out = subprocess.run(["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        return {"nvidia_smi": out}
    except Exception as e:  # no GPU (e.g. a dry run)
        return {"nvidia_smi": f"unavailable: {e}"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--items", default="data/items/items.parquet")
    ap.add_argument("--out", default="runs/smoke")
    sel = ap.add_mutually_exclusive_group(required=True)
    sel.add_argument("--smoke", type=int, help="stratified subset of this many items")
    sel.add_argument("--shard", help="k/n: every n-th item starting at k; all/n: every unfinished shard, one model load")
    ap.add_argument("--budgets", type=int, nargs="+", default=[2048, 16384])
    ap.add_argument("--samples", type=int, default=4, help="samples per item and budget")
    ap.add_argument("--style", choices=STYLES, default="think")
    ap.add_argument("--template-kwargs", default='{"enable_thinking": true}',
                    help='JSON passed to apply_chat_template, e.g. {"reasoning_effort": "high"}')
    ap.add_argument("--temperature", type=float, default=0.6)
    ap.add_argument("--top-p", type=float, default=0.95)
    ap.add_argument("--top-k", type=int, default=20)
    ap.add_argument("--max-num-seqs", type=int, default=256)
    ap.add_argument("--gpu-mem", type=float, default=0.92)
    ap.add_argument("--kv-cache-dtype", default="auto")
    ap.add_argument("--quantization", default=None)
    ap.add_argument("--trust-remote-code", action="store_true")
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--validate", action="store_true",
                    help="stop after the first shard if no_think_end > 5 %% or unparsed > 3 %% (template/parsing bug)")
    args = ap.parse_args()

    from vllm import LLM

    style = STYLES[args.style]
    all_items = pd.read_parquet(args.items)
    out_dir = Path(args.out) / args.model.replace("/", "__")
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.shard and args.shard.startswith("all/"):
        n = int(args.shard.split("/")[1])
        jobs = [select_items(all_items, None, f"{k}/{n}", args.seed) for k in range(n)]
    else:
        jobs = [select_items(all_items, args.smoke, args.shard, args.seed)]
    jobs = [(it, tag) for it, tag in jobs if not (out_dir / f"summary_{tag}.json").exists()]
    if not jobs:
        print(f"{out_dir}: all shards done, skipping (delete summary_*.json to rerun)")
        return

    t0 = time.perf_counter()
    llm = LLM(model=args.model, max_model_len=max(args.budgets) + 2048,
              gpu_memory_utilization=args.gpu_mem, max_num_seqs=args.max_num_seqs,
              enable_prefix_caching=True, kv_cache_dtype=args.kv_cache_dtype,
              quantization=args.quantization, trust_remote_code=args.trust_remote_code,
              seed=args.seed)
    load_s = time.perf_counter() - t0
    for i, (items, tag) in enumerate(jobs):
        summary = run_shard(llm, args, style, items, tag, out_dir, load_s if i == 0 else 0.0)
        if args.validate and i == 0:
            n_rows = sum(summary["status_counts"].values())
            bad_end = summary["status_counts"].get("no_think_end", 0) / n_rows
            unparsed = max(b["frac_unparsed"] for b in summary["by_budget"])
            if bad_end > 0.05 or unparsed > 0.03:
                msg = f"no_think_end {bad_end:.1%}, unparsed {unparsed:.1%} in {tag}"
                (out_dir / "FAILED_VALIDATION").write_text(msg + "\n")
                print("VALIDATION FAILED:", msg)
                raise SystemExit(3)


def run_shard(llm, args, style: dict, items: pd.DataFrame, tag: str, out_dir: Path, load_s: float) -> dict:
    from vllm import SamplingParams
    from vllm.inputs import TokensPrompt
    import vllm

    done_flag = out_dir / f"summary_{tag}.json"
    tok = llm.get_tokenizer()
    tkw = json.loads(args.template_kwargs)
    force_ids = tok.encode(style["force"], add_special_tokens=False)

    # ---- phase 1: think (and maybe answer) within the budget -------------------------
    prompts, params, meta = [], [], []
    for it in items.itertuples():
        msgs = [{"role": "user", "content": PROMPT.format(problem=it.problem)}]
        text = tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True, **tkw)
        ids = tok.encode(text, add_special_tokens=False)
        for b in args.budgets:
            prompts.append(TokensPrompt(prompt_token_ids=ids))
            params.append(SamplingParams(
                n=args.samples, temperature=args.temperature, top_p=args.top_p,
                top_k=args.top_k, max_tokens=b, skip_special_tokens=False,
                seed=args.seed + zlib.crc32(f"{it.item_id}|{b}".encode()) % 1_000_000))  # same seed whatever the sharding
            meta.append({"item_id": it.item_id, "stratum": it.stratum, "gold": str(it.answer),
                         "budget": b, "prompt_ids": ids})
    t1 = time.perf_counter()
    outs = llm.generate(prompts, params)
    phase1_s = time.perf_counter() - t1

    rows, cont_prompts, cont_params, cont_rows = [], [], [], []
    for m, o in zip(meta, outs):
        for s, c in enumerate(o.outputs):
            gen = list(c.token_ids)
            text = tok.decode(gen, skip_special_tokens=False)
            j = text.find(style["end"])
            think = len(tok.encode(text[:j], add_special_tokens=False)) if j >= 0 else len(gen)
            if j < 0 and c.finish_reason == "length":
                status, extra, cap = "forced", force_ids, FORCE_MAX_TOKENS
            elif j < 0:
                status, extra, cap = "no_think_end", None, 0   # template problem if frequent
            elif c.finish_reason == "length":
                status, extra, cap = "answer_cut", [], ANSWER_MAX_TOKENS
            else:
                status, extra, cap = "natural", None, 0
            row = {"model": args.model, "item_id": m["item_id"], "stratum": m["stratum"],
                   "budget": m["budget"], "sample": s, "status": status,
                   "think_tokens": think, "phase1_tokens": len(gen), "phase2_tokens": 0,
                   "capped": int(j < 0 and c.finish_reason == "length"),
                   "text": text, "gold": m["gold"]}
            rows.append(row)
            if extra is not None:
                cont_prompts.append(TokensPrompt(prompt_token_ids=m["prompt_ids"] + gen + extra))
                cont_params.append(SamplingParams(temperature=0.0, max_tokens=cap,
                                                  skip_special_tokens=False))
                cont_rows.append(row)

    # ---- phase 2: force or finish the answer ------------------------------------------
    t2 = time.perf_counter()
    cont_outs = llm.generate(cont_prompts, cont_params) if cont_prompts else []
    phase2_s = time.perf_counter() - t2
    for row, o in zip(cont_rows, cont_outs):
        c = o.outputs[0]
        row["phase2_tokens"] = len(c.token_ids)
        prefix = style["force"] if row["status"] == "forced" else ""
        row["text"] += prefix + tok.decode(list(c.token_ids), skip_special_tokens=False)

    for row in rows:
        row["answer"] = last_boxed(row["text"])
        row["correct"] = grade(row["answer"], row.pop("gold"))

    with open(out_dir / f"samples_{tag}.jsonl", "w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")

    df = pd.DataFrame(rows)
    tok1, tok2 = int(df["phase1_tokens"].sum()), int(df["phase2_tokens"].sum())
    by_budget = df.groupby("budget").agg(
        mean_think=("think_tokens", "mean"), frac_capped=("capped", "mean"),
        accuracy=("correct", "mean"), frac_unparsed=("correct", lambda x: x.isna().mean()))
    summary = {
        "model": args.model, "tag": tag, "n_items": int(items.shape[0]),
        "samples": args.samples, "budgets": args.budgets,
        "load_s": round(load_s, 1), "phase1_s": round(phase1_s, 1), "phase2_s": round(phase2_s, 1),
        "phase1_tokens": tok1, "phase2_tokens": tok2,
        "phase1_tok_per_s": round(tok1 / phase1_s, 1) if phase1_s else None,
        "phase2_requests": len(cont_prompts),
        "status_counts": df["status"].value_counts().to_dict(),
        "by_budget": by_budget.round(4).reset_index().to_dict(orient="records"),
        "settings": {k: v for k, v in vars(args).items() if k not in ("items", "out")},
        "versions": {"vllm": vllm.__version__, "python": platform.python_version()},
        "gpu": gpu_info(),
    }
    done_flag.write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: summary[k] for k in
                      ("model", "load_s", "phase1_s", "phase2_s", "phase1_tok_per_s",
                       "status_counts")}, indent=2))
    return summary


if __name__ == "__main__":
    main()
