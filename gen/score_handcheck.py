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

Error reasons: for every row finally coded 0, the coders' main reason (error_type) and the paragraph of the first wrong step
(where) go to handcheck/errors.csv. Equal reasons are final; different ones are 'disputed' unless resolutions.csv has an
error_type column for that row. The script prints agreement on the reason and a table of reasons by model and budget.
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


FIELDS = ("comment", "error_type", "where")


def person_rows(d):
    """{check_id: {code, comment, error_type, where}} from codes.csv, or else from codes.xlsx."""
    if (d / "codes.csv").exists():
        rows = list(csv.DictReader(open(d / "codes.csv")))
    else:
        rows = []
        for ws in list(load_workbook(d / "codes.xlsx", read_only=True))[1:]:
            t = list(ws.iter_rows(values_only=True))
            rows += [dict(zip(t[0], r)) for r in t[1:]]
    return {r["check_id"]: {"code": norm(r.get("code")), **{f: str(r.get(f) or "").strip() for f in FIELDS}} for r in rows}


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
rows = {p: person_rows(d / f"person{p}") for p in people}
codes = {p: {i: r["code"] for i, r in rows[p].items()} for p in people}
res_rows = list(csv.DictReader(open(d / "resolutions.csv"))) if (d / "resolutions.csv").exists() else []
res = {r["check_id"]: norm(r["code"]) for r in res_rows}
res_err = {r["check_id"]: r["error_type"].strip() for r in res_rows if (r.get("error_type") or "").strip()}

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

# ---- why the model is wrong ----
E, agree = [], []
for i, k in key.items():
    if final.get(i) != 0 or k["tab"] == "Disagreements":
        continue
    given = {p: rows[int(p)].get(i, {}) for p in k["coders"].split(";")}
    types = [g.get("error_type", "") for g in given.values() if g.get("code") == "0" and g.get("error_type")]
    if len(types) == 2:
        agree.append(types[0] == types[1])
    reason = res_err.get(i) or (types[0] if types and len(set(types)) == 1 else ("disputed" if types else "missing"))
    E.append({"check_id": i, "tab": k["tab"], "model": k["model"] or "several", "item_id": k["item_id"], "stratum": k["stratum"],
              "budget": k["budget"], "status": k["status"], "error_type": reason,
              **{f"person{p}_{f}": g.get(f, "") for p, g in given.items() for f in ("error_type",) + FIELDS[2:] + FIELDS[:1]}})
if E:
    cols = sorted({c for e in E for c in e}, key=lambda c: (c.startswith("person"), c))
    with open(d / "errors.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, list(E[0])[:8] + [c for c in cols if c.startswith("person")], lineterminator="\n")
        w.writeheader()
        w.writerows(E)
    print(f"\nWhy the model is wrong: {len(E)} rows finally coded 0 (Sample and Suspected misses) -> {d}/errors.csv")
    if agree:
        print(f"  both coders gave the same main reason in {sum(agree)} of {len(agree)} double-coded rows ({sum(agree) / len(agree):.0%})")
    reasons = sorted({e["error_type"] for e in E}, key=lambda r: -sum(e["error_type"] == r for e in E))
    short = lambda m: m.split("/")[-1].replace("NVIDIA-", "").replace("-30B-A3B-FP8", "")[:14]
    models = sorted({e["model"] for e in E})
    print(f"  {'reason':16}{'all':>5}{'2k':>5}{'16k':>5}  " + "".join(f"{short(m):>15}" for m in models))
    for r in reasons:
        x = [e for e in E if e["error_type"] == r]
        print(f"  {r:16}{len(x):5}{sum(e['budget'] == '2048' for e in x):5}{sum(e['budget'] == '16384' for e in x):5}  "
              + "".join(f"{sum(e['model'] == m for e in x):15}" for m in models))
    print("  Suspected misses group traces of several models and budgets: they count under 'all' and 'several' only.")
    print("  Sample rows oversample wrong answers by design, so read these as counts, not shares of all errors.")
