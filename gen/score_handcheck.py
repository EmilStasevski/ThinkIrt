#!/usr/bin/env python3
"""Turn the filled-in hand check into a grader error rate (plan §10).

  uv run --with openpyxl python gen/score_handcheck.py

An error is a row where the human code differs from the automatic verdict (unparsed counts as graded wrong).
The sample oversamples wrong and unparsed answers, so the plan's Beta(1 + e, 151 - e) describes the sample, not the
whole run. The second figure reweights: one Beta(1, 1) posterior per verdict x forced/finished group, averaged with
the group's share of all traces. Once the Disagreements tab is fully coded, wrongly accepted answers are counted there
exactly (an accepted answer identical to the gold string cannot be a grading error), and only the rest is estimated.
"""
import argparse, csv, random
from collections import defaultdict
from pathlib import Path

from openpyxl import load_workbook


def read(path, tab):
    rows = list(load_workbook(path, read_only=True)[tab].iter_rows(values_only=True))
    out = {}
    for r in rows[1:]:
        d = dict(zip(rows[0], r))
        code = "" if d["code"] is None else str(d["code"]).strip()
        code = {"1.0": "1", "0.0": "0"}.get(code, code)
        assert code in ("", "0", "1", "?"), f"{path} {tab} {d['check_id']}: code must be 1, 0 or ?, not {code!r}"
        out[d["check_id"]] = {**d, "code": code}
    return out


def summary(draws):
    draws = sorted(draws)
    q = lambda p: draws[int(p * len(draws))]
    return f"mean {sum(draws) / len(draws):.2%}, 95 % upper bound {q(0.95):.2%}"


ap = argparse.ArgumentParser()
ap.add_argument("--dir", default="handcheck")
ap.add_argument("--draws", type=int, default=100_000)
a = ap.parse_args()
d, rng = Path(a.dir), random.Random(2027)
key = {r["check_id"]: r for r in csv.DictReader(open(d / "key.csv"))}
DIS = read(d / "coder_A.xlsx", "Disagreements")
census = all(r["code"] in ("0", "1") for r in DIS.values())
A, B = read(d / "coder_A.xlsx", "Sample"), read(d / "coder_B.xlsx", "Sample")

coded = {i: int(r["code"]) for i, r in A.items() if r["code"] in ("0", "1")}
print(f"Sample: {len(coded)} of {len(key)} coded, {sum(r['code'] == '?' for r in A.values())} marked '?'")
if coded:
    err = {i: int(c != (key[i]["verdict"] == "correct")) for i, c in coded.items()}
    e, n = sum(err.values()), len(err)
    print(f"  errors: {e} of {n}", [i for i in err if err[i]])
    print("  plan's posterior, sample only:  ", summary([rng.betavariate(1 + e, 1 + n - e) for _ in range(a.draws)]))
    pop, cells, groups = defaultdict(int), set(), defaultdict(list)
    for i, r in key.items():
        g = (r["verdict"], r["end"] if r["verdict"] != "unparsed" else "any")
        cell = (g, r["model"] if r["verdict"] != "unparsed" else "all")
        if cell not in cells:
            cells.add(cell)
            pop[g] += int(r["cell_population"])
        if i in err:
            groups[g].append(err[i])
    N = sum(pop.values())
    for g in sorted(pop):
        print(f"    {g[0]:9}{g[1]:9} share of traces {pop[g] / N:6.1%}   errors {sum(groups[g])} of {len(groups[g])}")
    known = sum(int(r["n_traces"]) for r in DIS.values() if r["code"] == "0") / N if census else 0
    est = [g for g in pop if not (census and g[0] == "correct")]
    print("  reweighted to all traces:       ", summary([
        known + sum(pop[g] / N * rng.betavariate(1 + sum(groups[g]), 1 + len(groups[g]) - sum(groups[g])) for g in est)
        for _ in range(a.draws)]))
    print(f"    wrongly accepted answers: {f'counted exactly, {known:.2%} of all traces' if census else 'estimated from 48 rows, so mostly prior; code the Disagreements tab for the exact count'}")
    if n < len(key):
        print("  (preliminary: not every row is coded)")

pair = [(coded[i], int(r["code"])) for i, r in B.items() if i in coded and r["code"] in ("0", "1")]
if pair:
    n = len(pair)
    po = sum(x == y for x, y in pair) / n
    pa, pb = sum(x for x, _ in pair) / n, sum(y for _, y in pair) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    print(f"Two coders: {n} rows, agreement {po:.1%}, Cohen's kappa {'n/a' if pe == 1 else f'{(po - pe) / (1 - pe):.2f}'}")

for tab, bad, what in (("Disagreements", "0", "accepted by mistake"), ("Suspected misses", "1", "rejected by mistake")):
    T = read(d / "coder_A.xlsx", tab)
    hit = [r for r in T.values() if r["code"] == bad]
    print(f"{tab}: {sum(r['code'] != '' for r in T.values())} of {len(T)} coded; {what}: {len(hit)} answers, "
          f"{sum(int(r['n_traces']) for r in hit)} traces", [r["check_id"] for r in hit])
