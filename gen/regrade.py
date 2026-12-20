#!/usr/bin/env python3
"""Regrade the saved traces with a fixed grader and compare before / after. No GPU needed.

What the fix changes, compared with the quick grading in gen.py (last \\boxed{} + Math-Verify):
  1. Boxes are read from the text after the thinking; empty ones (\\boxed{} quoted from the prompt) are ignored.
  2. Boxes that form one list (\\boxed{3}, \\boxed{5}, and \\boxed{7}) are read together: "3, 5, 7".
  3. Spacing commands, \\\\[4pt] and doubled backslashes are cleaned before parsing, as is "cot x" without its backslash; "v = ..." is also tried without "v =".
  4. A vector written as a tuple (-7, 16, 5) equals the same column vector, if the gold answer is a column vector.
The extraction never looks at the gold answer. If the text after the thinking holds no complete box, the old answer is used.

  uv run --with pandas --with pyarrow --with "math-verify[antlr4_13_2]==0.9.0" python gen/regrade.py
Writes results/regrade/{accuracy_before_after,items_before_after,changed_answers}.csv, runs/regraded/verdicts.csv (one row per
trace). It does not touch results/full/.
"""
import argparse, csv, glob, json, re, sys
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from gen import grade as grade_old, last_boxed   # the original grader, for the control

# text allowed between two boxes of one list
LIST_SEP = re.compile(r"(?:\s|\$|,|;|\band\b|\bor\b|\\quad|\\qquad|\\text\{\s*(?:and|or)\s*\}|\\[,;:!()\[\]]|\*\*)*")


def complete_boxes(text):
    """(start, end, content) of every complete, non-empty \\boxed{...}."""
    out = []
    for m in re.finditer(r"\\boxed\{", text):
        depth, j = 1, m.end()
        while j < len(text) and depth:
            depth += (text[j] == "{") - (text[j] == "}")
            j += 1
        if depth == 0 and text[m.end():j - 1].strip():
            out.append((m.start(), j, text[m.end():j - 1].strip()))
    return out


def extract(text, model):
    """Last answer the model gives after its thinking: one box, or a list spread over several boxes."""
    end = "<|channel|>final" if "gpt-oss" in model else "</think>"
    j = text.find(end)
    b = complete_boxes(text[j + len(end):]) if j >= 0 else []
    if not b:
        return last_boxed(text)
    final = text[j + len(end):]
    run = [b[-1]]
    for prev in reversed(b[:-1]):
        gap = final[prev[1]:run[0][0]]
        # a paragraph break without a comma or "and" separates two statements of the answer, not two list entries
        if not LIST_SEP.fullmatch(gap) or not re.search(r",|;|and|or", gap):
            break
        run.insert(0, prev)
    return ", ".join(dict.fromkeys(x[2] for x in run))


def clean(s):
    s = re.sub(r"\s+", " ", s)                                  # line breaks inside a vector
    s = re.sub(r"\\\\(?=[a-zA-Z]{2,})", r"\\", s)              # \\dfrac -> \dfrac
    s = re.sub(r"\\\\\s*\[\s*-?[\d.]+\s*(pt|em|ex|mm)\s*\]", r"\\\\", s)
    s = re.sub(r"\\displaystyle|(?<!\\)\\[,;:!]", " ", s)
    s = re.sub(r"(?<=\d) +(?=\d{3}(?!\d))", "", s)              # 58\,500 -> 58500
    s = re.sub(r"(?<![\\a-zA-Z])(sin|cos|tan|cot|sec|csc|ln|log)(?![a-zA-Z])", r"\\\1", s)   # cot x -> \cot x
    return s.strip()


def variants(a, gold):
    """Equivalent ways to write the answer, tried in turn."""
    c = clean(a)
    out = [a, c]
    if "=" in c and "=" not in gold and not re.search(r",|\\text", re.sub(r"\\begin.*?\\end\{.matrix\}", "", c, flags=re.S)):
        out.append(c.rsplit("=", 1)[1].strip())
    g = re.fullmatch(r"\\begin\{pmatrix\}(.*)\\end\{pmatrix\}", gold.strip(), flags=re.S)
    if g and "&" not in gold:
        for x in list(out):
            t = re.fullmatch(r"(?:\\left)?\((.*?)(?:\\right)?\)", x, flags=re.S)
            if t and t[1].count(",") == g[1].count("\\\\"):
                out.append("\\begin{pmatrix}" + t[1].replace(",", " \\\\ ") + "\\end{pmatrix}")
    return list(dict.fromkeys(out))


@lru_cache(None)
def old(a, gold):
    return grade_old(a, gold)


@lru_cache(None)
def new(a, gold):
    if a is None:
        return None
    v = [old(x, gold) for x in variants(a, gold)]
    return 1 if 1 in v else 0 if 0 in v else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default="runs/full")
    ap.add_argument("--items", default="data/items/items.parquet")
    ap.add_argument("--out", default="results/regrade")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    gold = {i: str(g) for i, g in pd.read_parquet(a.items).set_index("item_id")["answer"].items()}

    rows, control = [], 0
    for f in sorted(glob.glob(f"{a.runs}/*/samples_shard*.jsonl")):
        for line in open(f):
            r = json.loads(line)
            g = gold[r["item_id"]]
            control += old(r["answer"], g) != r["correct"]
            r["answer_new"] = extract(r["text"], r["model"])
            r["new"] = new(r["answer_new"], g)
            del r["text"]
            rows.append(r)
    print(f"control: old grader rerun on {len(rows)} saved answers, {control} verdicts differ from the saved ones")
    if control:
        sys.exit("the comparison would not be valid; check the math-verify version")

    name = {1: "correct", 0: "wrong", None: "unparsed"}
    print("before -> after:", dict(Counter(f"{name[r['correct']]} -> {name[r['new']]}" for r in rows)))

    G, I, C = defaultdict(list), defaultdict(list), defaultdict(Counter)
    for r in rows:
        pair = (r["correct"] or 0, r["new"] or 0)
        for s in ("all", r["stratum"]):
            G[r["model"], s, r["budget"]].append(pair)
        I[r["item_id"], r["budget"]].append(pair)
        if r["correct"] != r["new"]:
            C[r["item_id"], name[r["correct"]], name[r["new"]], r["answer"] or "", r["answer_new"] or ""][r["model"]] += 1

    def table(path, head, data):
        with open(out / path, "w", newline="") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(head)
            w.writerows(data)

    def stats(p):
        n = len(p)
        x, y = sum(u for u, _ in p), sum(v for _, v in p)
        return [n, f"{x / n:.4f}", f"{y / n:.4f}", y - x]
    h = ["n", "accuracy_before", "accuracy_after", "extra_correct"]
    table("accuracy_before_after.csv", ["model", "stratum", "budget", *h], [[*k, *stats(p)] for k, p in sorted(G.items())])
    table("items_before_after.csv", ["item_id", "budget", *h],
          sorted(([*k, *stats(p)] for k, p in I.items() if any(u != v for u, v in p)), key=lambda t: -abs(t[-1])))
    table("changed_answers.csv", ["item_id", "gold", "before", "after", "answer_before", "answer_after", "n_traces"],
          [[k[0], gold[k[0]], *k[1:], sum(c.values())] for k, c in sorted(C.items(), key=lambda t: (-sum(t[1].values()), t[0]))])

    Path("runs/regraded").mkdir(parents=True, exist_ok=True)
    cols = ["model", "item_id", "budget", "sample", "correct", "new", "answer_new"]
    pd.DataFrame(rows)[cols].astype({"correct": "Int64", "new": "Int64"}).to_csv("runs/regraded/verdicts.csv", index=False)

    for m, s, b in sorted(G):
        if s == "all":
            print(f"{m:45} {b:6}", stats(G[m, s, b]))


if __name__ == "__main__":
    main()
