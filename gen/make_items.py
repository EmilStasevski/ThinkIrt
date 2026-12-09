#!/usr/bin/env python3
"""Build the frozen item file data/items/items.parquet (plan §5).

  L1        MATH-500 level 1, all items
  L2..L5    MATH-500 levels 2-5, 90 each, allocated to subjects proportionally
  AIME-old  AIME 2024 + 2025 (60)
  AIME-26   AIME 2026 (30)

  python gen/make_items.py --out data/items/items.parquet --seed 2027
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
from datasets import load_dataset


def col(df: pd.DataFrame, *names: str) -> pd.Series:
    for n in names:
        if n in df.columns:
            return df[n]
    raise KeyError(f"none of {names} in {list(df.columns)}")


def proportional(counts: pd.Series, total: int) -> pd.Series:
    """Largest-remainder allocation of `total` across groups, capped at group size."""
    raw = counts / counts.sum() * total
    alloc = np.floor(raw).astype(int)
    for k in (raw - alloc).sort_values(ascending=False).index[: total - alloc.sum()]:
        alloc[k] += 1
    return alloc.clip(upper=counts)


def aime(name: str, split: str, year: int, stratum: str) -> pd.DataFrame:
    d = load_dataset(name, split=split).to_pandas()
    idx = col(d, "id", "problem_idx", "ID", "url")
    return pd.DataFrame({
        "item_id": [f"aime{year}_{i:02d}" for i in range(1, len(d) + 1)],
        "stratum": stratum, "source": name, "level": 6, "subject": "AIME",
        "problem": col(d, "problem", "Problem").astype(str),
        "answer": col(d, "answer", "Answer").astype(str).str.strip(),
        "released": f"{year}-02", "orig_id": idx.astype(str)})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/items/items.parquet")
    ap.add_argument("--per-level", type=int, default=90)
    ap.add_argument("--seed", type=int, default=2027)
    args = ap.parse_args()
    rng = np.random.default_rng(args.seed)

    m = load_dataset("HuggingFaceH4/MATH-500", split="test").to_pandas()
    print("MATH-500 level counts:", m["level"].value_counts().sort_index().to_dict())
    parts = [m[m["level"] == 1]]
    for lvl in (2, 3, 4, 5):
        g = m[m["level"] == lvl]
        alloc = proportional(g["subject"].value_counts(), args.per_level)
        for subj, k in alloc.items():
            s = g[g["subject"] == subj]
            parts.append(s.iloc[rng.choice(len(s), size=k, replace=False)])
    mm = pd.concat(parts)
    math_items = pd.DataFrame({
        "item_id": "math_" + mm["unique_id"].str.replace(r"[^A-Za-z0-9]+", "_", regex=True)
                                          .str.replace(r"_json$", "", regex=True),
        "stratum": "L" + mm["level"].astype(str), "source": "HuggingFaceH4/MATH-500",
        "level": mm["level"].astype(int), "subject": mm["subject"],
        "problem": mm["problem"], "answer": mm["answer"].astype(str),
        "released": "2021-03", "orig_id": mm["unique_id"]})

    items = pd.concat([
        math_items,
        aime("HuggingFaceH4/aime_2024", "train", 2024, "AIME-old"),
        aime("MathArena/aime_2025", "train", 2025, "AIME-old"),
        aime("MathArena/aime_2026", "train", 2026, "AIME-26"),
    ], ignore_index=True).sort_values("item_id").reset_index(drop=True)
    assert items["item_id"].is_unique

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    items.to_parquet(out, index=False)
    sha = hashlib.sha256(out.read_bytes()).hexdigest()
    print(items.groupby("stratum").size().to_string())
    print(f"{len(items)} items -> {out}\nsha256 {sha}")


if __name__ == "__main__":
    main()
