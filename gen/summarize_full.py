#!/usr/bin/env python3
"""Aggregate the full run's raw samples into small tables (results/full/*.csv) and copy the shard summaries.

Unparsed answers count as wrong here; the accuracy inside the copied shard summaries leaves them out instead,
so it can be slightly higher. Raw traces stay out of the repository.
  python gen/summarize_full.py --runs runs/full --out results/full
"""
import argparse, csv, glob, json, os, shutil
from collections import defaultdict

ap = argparse.ArgumentParser()
ap.add_argument("--runs", default="runs/full")
ap.add_argument("--out", default="results/full")
a = ap.parse_args()

groups, keys, info = defaultdict(list), set(), {}
for d in sorted(glob.glob(f"{a.runs}/*/")):
    slug = os.path.basename(d.rstrip("/"))
    shards = sorted(glob.glob(d + "summary_shard*.json"))
    S = [json.load(open(f)) for f in shards]
    kv = {s["settings"]["kv_cache_dtype"] for s in S}
    assert len(kv) == 1, (slug, kv)
    info[S[0]["model"]] = (kv.pop(), sum(s["phase1_s"] + s["phase2_s"] for s in S) / 3600)
    os.makedirs(f"{a.out}/{slug}", exist_ok=True)
    for f in shards:
        shutil.copy(f, f"{a.out}/{slug}/")
    for f in sorted(glob.glob(d + "samples_shard*.jsonl")):
        for line in open(f):
            r = json.loads(line)
            k = (r["model"], r["item_id"], r["budget"], r["sample"])
            assert k not in keys, f"duplicate {k}"
            keys.add(k)
            row = (r["correct"] or 0, int(r["correct"] is None), r["capped"], r["think_tokens"])
            for stratum in ("all", r["stratum"]):
                groups[r["model"], stratum, r["budget"]].append(row)

with open(f"{a.out}/accuracy.csv", "w", newline="") as fh:
    w = csv.writer(fh, lineterminator="\n")
    w.writerow("model kv_cache gpu_hours stratum budget n accuracy frac_unparsed frac_capped mean_think_tokens".split())
    for (m, s, b), rows in sorted(groups.items()):
        n = len(rows)
        acc, unp, cap, think = (sum(c) / n for c in zip(*rows))
        w.writerow([m, info[m][0], f"{info[m][1]:.2f}", s, b, n, f"{acc:.4f}", f"{unp:.4f}", f"{cap:.4f}", f"{think:.0f}"])
print(f"{len(keys)} samples, {len(info)} models, {sum(h for _, h in info.values()):.1f} GPU-h")
