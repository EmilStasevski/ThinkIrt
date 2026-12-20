#!/usr/bin/env python3
"""Turn the four people's hand-check codes into agreement figures and a grader error rate (plan §10).

  uv run --with openpyxl python gen/score_handcheck.py

Codes are read from handcheck/personN/codes.csv (downloaded from check.html) or, if that file is missing, from codes.xlsx.
Rows coded by two people: equal codes are final; different codes (or a '?') go to handcheck/conflicts.csv. Settle them
together and write the agreed code into handcheck/resolutions.csv (columns check_id, code, note); they then count as final.

Error rate: an error is a Sample row whose final code differs from the automatic verdict (unparsed counts as wrong).
Wrong and unparsed answers are oversampled, so besides the plan's Beta(1 + e, 1 + n - e) for the sample, the script
reweights: one Beta(1, 1) posterior per verdict x forced/finished group, averaged with the group's share of all traces.
Once every Disagreement is final, wrongly accepted answers are counted exactly instead of estimated.
"""
import argparse, csv, random
from collections import defaultdict
from itertools import combinations
from pathlib import Path

from openpyxl import load_workbook


def norm(c):
    c = "" if c is None else str(c).strip()
    c = {"1.0": "1", "0.0": "0"}.get(c, c)
    assert c in ("", "0", "1", "?"), f"code must be 1, 0 or ?, not {c!r}"
    return c


def person_codes(d):
    if (d / "codes.csv").exists():
        return {r["check_id"]: norm(r["code"]) for r in csv.DictReader(open(d / "codes.csv"))}
    out = {}
    for ws in list(load_workbook(d / "codes.xlsx", read_only=True))[1:]:
        rows = list(ws.iter_rows(values_only=True))
        for r in rows[1:]:
            out[r[0]] = norm(dict(zip(rows[0], r))["code"])
    return out


def kappa(pairs):
    n = len(pairs)
    po = sum(x == y for x, y in pairs) / n
    pa, pb = sum(x for x, _ in pairs) / n, sum(y for _, y in pairs) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return po, (po - pe) / (1 - pe) if pe < 1 else float("nan")


def summary(draws):
    draws = sorted(draws)
    return f"mean {sum(draws) / len(draws):.2%}, 95 % upper bound {draws[int(0.95 * len(draws))]:.2%}"


ap = argparse.ArgumentParser()
ap.add_argument("--dir", default="handcheck")
ap.add_argument("--draws", type=int, default=100_000)
a = ap.parse_args()
d, rng = Path(a.dir), random.Random(2027)
key = {r["check_id"]: r for r in csv.DictReader(open(d / "key.csv"))}
people = sorted(int(p.name[6:]) for p in d.glob("person*") if p.is_dir())
codes = {p: person_codes(d / f"person{p}") for p in people}
res = {r["check_id"]: norm(r["code"]) for r in csv.DictReader(open(d / "resolutions.csv"))} if (d / "resolutions.csv").exists() else {}

final, conflicts, pairwise = {}, [], defaultdict(list)
for i, k in key.items():
    cs = {int(p): codes[int(p)].get(i, "") for p in k["coders"].split(";")}
    given = [c for c in cs.values() if c]
    if i in res and res[i] in ("0", "1"):
        final[i] = int(res[i])
    elif given and len(given) == len(cs) and len(set(given)) == 1 and given[0] != "?":
        final[i] = int(given[0])
    elif len(given) == len(cs):
        conflicts.append({"check_id": i, "tab": k["tab"], "item_id": k["item_id"], **{f"person{p}": c for p, c in cs.items()}})
    if len(cs) == 2 and all(c in ("0", "1") for c in cs.values()):
        pairwise[tuple(sorted(cs))].append(tuple(int(cs[p]) for p in sorted(cs)))

print("Progress per person:")
for p in people:
    mine = [i for i, k in key.items() if str(p) in k["coders"].split(";")]
    print(f"  person{p}: {sum(bool(codes[p].get(i)) for i in mine)} of {len(mine)} coded")
allpairs = [x for v in pairwise.values() for x in v]
if allpairs:
    po, kp = kappa(allpairs)
    print(f"Cross check: {len(allpairs)} double-coded rows, agreement {po:.1%}, Cohen's kappa {kp:.2f}")
    for pr, v in sorted(pairwise.items()):
        print(f"  person{pr[0]} & person{pr[1]}: {len(v)} rows, agreement {kappa(v)[0]:.1%}")
with open(d / "conflicts.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, ["check_id", "tab", "item_id"] + [f"person{p}" for p in people], lineterminator="\n")
    w.writeheader()
    w.writerows(conflicts)
print(f"Conflicts to settle: {len(conflicts)} (handcheck/conflicts.csv -> agreed codes into handcheck/resolutions.csv)")

S = {i: k for i, k in key.items() if k["tab"] == "Sample"}
done = {i: c for i, c in final.items() if i in S}
DIS = {i: k for i, k in key.items() if k["tab"] == "Disagreements"}
census = all(i in final for i in DIS)
print(f"\nSample: {len(done)} of {len(S)} rows final")
if done:
    pop, seen, N = defaultdict(int), set(), 0
    for i, k in S.items():
        g = (k["verdict"], k["end"] if k["verdict"] != "unparsed" else "any")
        cell = (g, k["model"] if k["verdict"] != "unparsed" else "all")
        if cell not in seen:
            seen.add(cell)
            pop[g] += int(k["cell_population"])
    N = sum(pop.values())
    for label, col in (("OLD GRADER (numbers in results/full)", "verdict"), ("FIXED GRADER (gen/regrade.py)", "verdict_regraded")):
        err = {i: int(c != (S[i][col] == "correct")) for i, c in done.items()}
        e, n = sum(err.values()), len(err)
        groups = defaultdict(list)
        for i, x in err.items():
            k = S[i]
            groups[(k["verdict"], k["end"] if k["verdict"] != "unparsed" else "any")].append(x)
        print(f"\n{label}\n  errors: {e} of {n}", [i for i in err if err[i]])
        print("  plan's posterior, sample only:   ", summary([rng.betavariate(1 + e, 1 + n - e) for _ in range(a.draws)]))
        for g in sorted(pop):
            print(f"    {g[0]:9}{g[1]:9} share of traces {pop[g] / N:6.1%}   errors {sum(groups[g])} of {len(groups[g])}")
        known = sum(int(DIS[i]["n_traces"]) for i in DIS if final.get(i) == 0) / N if census else 0
        est = [g for g in pop if not (census and g[0] == "correct")]
        print("  reweighted to all traces:        ", summary([
            known + sum(pop[g] / N * rng.betavariate(1 + sum(groups[g]), 1 + len(groups[g]) - sum(groups[g])) for g in est)
            for _ in range(a.draws)]))
    if len(done) < len(S):
        print("  (preliminary: not every Sample row is final)")

print()
for tab, test, what in (
        ("Disagreements", lambda k, c: c == 0, "accepted by mistake, by both graders"),
        ("Suspected misses", lambda k, c: c == 1, "rejected by mistake by the old grader"),
        ("Suspected misses", lambda k, c: c == 1 and k["fixed_grader_accepts"] == "no", "still rejected by mistake after the fix"),
        ("Suspected misses", lambda k, c: c == 0 and k["fixed_grader_accepts"] == "yes", "accepted by mistake because of the fix")):
    T = {i: k for i, k in key.items() if k["tab"] == tab}
    hit = [i for i in T if i in final and test(T[i], final[i])]
    print(f"{tab}: {sum(i in final for i in T)} of {len(T)} final; {what}: {len(hit)} answers, "
          f"{sum(int(T[i]['n_traces']) for i in hit)} traces", hit)
