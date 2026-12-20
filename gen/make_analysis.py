#!/usr/bin/env python3
"""Raw traces -> the two analysis tables of plan §11 (small enough to commit, so brms runs without the raw traces).

  analysis/data/acc.csv  one row per model x item x budget: k correct out of n = 4
  analysis/data/len.csv  one row per trace: thinking tokens, right-censored at the budget when the budget was hit

k uses the fixed grader (gen/regrade.py, runs/regraded/verdicts.csv); k_old keeps the original grading. Unparsed = wrong.
log_params_c uses the ACTIVE parameter count from configs/models.csv (approximate, from the model cards).
  uv run --with pandas --with pyarrow python gen/make_analysis.py
"""
import glob, json, math
from pathlib import Path

import pandas as pd

items = pd.read_parquet("data/items/items.parquet").set_index("item_id")
models = pd.read_csv("configs/models.csv").set_index("llm")
lp = models["active_params_b"].map(math.log10)
models["log_params_c"] = (lp - lp.mean()).round(4)
v = pd.read_csv("runs/regraded/verdicts.csv").set_index(["model", "item_id", "budget", "sample"])

rows = []
for f in sorted(glob.glob("runs/full/*/samples_shard*.jsonl")):
    for line in open(f):
        r = json.loads(line)
        rows.append({k: r[k] for k in ("model", "item_id", "stratum", "budget", "sample", "think_tokens", "capped", "status", "correct")})
t = pd.DataFrame(rows)
t["correct_new"] = v.loc[list(zip(t.model, t.item_id, t.budget, t["sample"])), "new"].to_numpy()
assert len(t) == 31552 and t["correct_new"].notna().sum() + t["correct_new"].isna().sum() == len(t)
t["llm"] = t["model"].map(models["short"])
t["level"] = t["item_id"].map(items["level"])
t["level_c"] = (t["level"] - 3) / 2
t["log_params_c"] = t["model"].map(models["log_params_c"])
t["hi_c"] = t["budget"].map({2048: -0.5, 16384: 0.5})
t["post_cutoff"] = (t["stratum"] == "AIME-26").astype(int)

acc = (t.assign(k=t["correct_new"].fillna(0).astype(int), k_old=t["correct"].fillna(0).astype(int))
        .groupby(["llm", "item_id", "stratum", "level", "budget", "hi_c", "level_c", "log_params_c", "post_cutoff"], as_index=False)
        .agg(k=("k", "sum"), k_old=("k_old", "sum"), n=("k", "size"))
        .rename(columns={"item_id": "item"}))
assert (acc["n"] == 4).all() and len(acc) == 8 * 493 * 2

# think_tokens = 0 happens only if a model closed its thinking at once; log needs > 0
ln = t.assign(think=t["think_tokens"].clip(lower=1), cens=t["capped"].map({1: "right", 0: "none"}))
ln["log_think"] = ln["think"].map(math.log).round(5)
ln = ln[["llm", "item_id", "stratum", "level", "budget", "sample", "hi_c", "level_c", "log_params_c", "post_cutoff",
         "status", "think", "log_think", "cens"]].rename(columns={"item_id": "item"})
Path("analysis/data").mkdir(parents=True, exist_ok=True)
acc.to_csv("analysis/data/acc.csv", index=False)
ln.to_csv("analysis/data/len.csv", index=False)
print(f"acc {len(acc)} rows, len {len(ln)} rows; censored {(ln.cens == 'right').mean():.1%}; "
      f"think=0 traces {(t.think_tokens == 0).sum()}; capped below budget {((ln.cens == 'right') & (ln.think < ln.budget)).sum()}")
print(models[["short", "active_params_b", "log_params_c"]])
