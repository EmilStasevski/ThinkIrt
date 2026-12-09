#!/usr/bin/env python3
"""Turn smoke-test measurements into GPU-hour forecasts for the full run.

For each model it resamples smoke-test items within each stratum (items are the unit of
uncertainty), rebuilds the token cost of the full design, and divides by the throughput
measured in that same model's smoke run. It reports the median and the 90th percentile.

  python gen/extrapolate.py --smoke-dir runs/smoke --items data/items/items.parquet \
      --samples 4 --budgets 2048 16384 --gpu-hours 60

The design can differ from the smoke run (fewer samples, fewer budgets) as long as every
budget in --budgets was also run in the smoke test.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def load(smoke_dir: Path) -> tuple[pd.DataFrame, dict]:
    frames, summaries = [], {}
    for summ in sorted(smoke_dir.glob("*/summary_smoke*.json")):
        s = json.loads(summ.read_text())
        tag = s["tag"]
        df = pd.read_json(summ.parent / f"samples_{tag}.jsonl", lines=True)
        frames.append(df)
        summaries[s["model"]] = s
    if not frames:
        raise SystemExit(f"no smoke summaries under {smoke_dir}")
    return pd.concat(frames, ignore_index=True), summaries


def forecast(df: pd.DataFrame, s: dict, n_per_stratum: pd.Series, samples: int,
             budgets: list[int], safety: float, draws: int, rng) -> np.ndarray:
    """Draws of GPU-hours for one model under the full design."""
    d = df[df["budget"].isin(budgets)]
    missing = set(budgets) - set(d["budget"])
    if missing:
        raise SystemExit(f"{s['model']}: budgets {missing} were not run in the smoke test")
    # mean cost per item and budget (averaging over the smoke samples)
    per_item = (d.groupby(["stratum", "item_id", "budget"])
                  .agg(t1=("phase1_tokens", "mean"),
                       cont=("phase2_tokens", lambda x: (x > 0).mean()))
                  .reset_index())
    sec_per_tok = s["phase1_s"] / max(s["phase1_tokens"], 1)
    sec_per_cont = s["phase2_s"] / max(s["phase2_requests"], 1)
    hours = np.zeros(draws)
    for stratum, n_full in n_per_stratum.items():
        g = per_item[per_item["stratum"] == stratum]
        if g.empty:
            raise SystemExit(f"{s['model']}: no smoke items in stratum {stratum!r}")
        wide = g.pivot(index="item_id", columns="budget", values=["t1", "cont"])
        t1 = wide["t1"][budgets].sum(axis=1).to_numpy()      # tokens per item, all budgets
        cont = wide["cont"][budgets].sum(axis=1).to_numpy()  # phase-2 requests per item
        idx = rng.integers(0, len(t1), size=(draws, len(t1)))
        mean_t1, mean_cont = t1[idx].mean(axis=1), cont[idx].mean(axis=1)
        sec = n_full * samples * (mean_t1 * sec_per_tok + mean_cont * sec_per_cont)
        hours += sec / 3600
    return (hours + s["load_s"] / 3600) * safety


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke-dir", default="runs/smoke")
    ap.add_argument("--items", default="data/items/items.parquet")
    ap.add_argument("--samples", type=int, default=4)
    ap.add_argument("--budgets", type=int, nargs="+", default=[2048, 16384])
    ap.add_argument("--gpu-hours", type=float, default=60, help="GPU-hours you can spend")
    ap.add_argument("--safety", type=float, default=1.15,
                    help="multiplier for restarts, tail of the batch, other users")
    ap.add_argument("--draws", type=int, default=4000)
    ap.add_argument("--csv", default=None, help="optional path for the per-model table")
    args = ap.parse_args()

    rng = np.random.default_rng(1)
    df, summaries = load(Path(args.smoke_dir))
    n_per_stratum = pd.read_parquet(args.items)["stratum"].value_counts().sort_index()

    rows, total = [], np.zeros(args.draws)
    for model, s in summaries.items():
        h = forecast(df[df["model"] == model], s, n_per_stratum, args.samples,
                     args.budgets, args.safety, args.draws, rng)
        total += h
        rows.append({"model": model, "tok_per_s": s["phase1_tok_per_s"],
                     "hours_median": np.median(h), "hours_p90": np.quantile(h, 0.9)})
    table = pd.DataFrame(rows).sort_values("hours_median")
    pd.set_option("display.width", 120)
    print(table.round(2).to_string(index=False))
    p_over = (total > args.gpu_hours).mean()
    print(f"\nWhole panel: median {np.median(total):.1f} h, 90th percentile "
          f"{np.quantile(total, 0.9):.1f} h; P(total > {args.gpu_hours:g} h) = {p_over:.2f}")
    print("Go" if p_over < 0.10 else "Shrink the design: fewer samples, a lower cap or fewer models")
    if args.csv:
        table.to_csv(args.csv, index=False)


if __name__ == "__main__":
    main()
