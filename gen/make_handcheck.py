#!/usr/bin/env python3
"""Build the grading hand check (plan §10) from the raw traces: two Excel files to fill in and one key.

  handcheck/coder_A.xlsx  Sample (150 blind rows), Disagreements (Math-Verify vs plain string match), Suspected misses
  handcheck/coder_B.xlsx  Sample (30 of the same rows), for measuring agreement between two people
  handcheck/key.csv       model, status, automatic verdict and population size behind every sample row

Sample: 8 models x {forced, finished} x {3 graded correct, 5 graded wrong} = 128, plus 22 unparsed answers.
Wrong answers are oversampled because that is where an automatic grader hides its misses.
  uv run --with pandas --with pyarrow --with openpyxl python gen/make_handcheck.py
Overwrites the Excel files, so it refuses to run once they exist unless --force is given.
"""
import argparse, csv, glob, json, random, re, sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

N_CORRECT, N_WRONG, N_UNPARSED = 3, 5, 22          # per model x status cell; unparsed in total
B_ROWS = {"correct": 10, "wrong": 16, "unparsed": 4}
TAIL = 700                                          # characters of the final answer text shown


def boxes(text):
    """Contents of every complete \\boxed{...}, nested braces included."""
    out = []
    for m in re.finditer(r"\\boxed\{", text):
        depth, j = 1, m.end()
        while j < len(text) and depth:
            depth += (text[j] == "{") - (text[j] == "}")
            j += 1
        if depth == 0:
            out.append(text[m.end():j - 1].strip())
    return out


def final_text(r):
    """What the model wrote after its thinking, without special tokens."""
    end = "<|channel|>final" if "gpt-oss" in r["model"] else "</think>"
    j = r["text"].find(end)
    t = r["text"][j + len(end):] if j >= 0 else r["text"][-TAIL:]
    return re.sub(r"<[|｜][^<>]{1,40}[|｜]>|</s>", "", t).strip()


def norm(s):
    """Remove differences that are only LaTeX formatting."""
    s = re.sub(r"\\[dt]frac", r"\\frac", s)
    s = re.sub(r"\\(left|right|displaystyle|quad|qquad|!|,|;|:)|\^\{?\\circ\}?|\\\$|\\%|[%$]", "", s)
    s = re.sub(r"\\(text|mbox|mathrm|textbf)\{([^{}]*)\}", r"\2", s)
    s = re.sub(r"\\frac\s*(\d)\s*(\d)", r"\\frac{\1}{\2}", s)
    s = re.sub(r"\\frac\s*(\d)\{", r"\\frac{\1}{", s)
    s = re.sub(r"\\sqrt\s*(\d)", r"\\sqrt{\1}", s)
    s = re.sub(r"\s+", "", s).rstrip(".")
    s = re.sub(r"(?<=\d),(?=\d{3}(\D|$))", "", s)
    if re.fullmatch(r"\d+", s):
        s = str(int(s))
    return "0" + s if s.startswith(".") else s


def parts(s):
    """Sorted components of a list or a±b; tuples and vectors stay in order, intervals keep their brackets."""
    s = re.sub(r"\\\\\[\d+pt\]", r"\\\\", s)
    s = re.sub(r"(?<!\\)\\frac", r"\\frac", s)
    s = norm(s)
    if "\\infty" in s or "]" in s or "[" in s:
        return [s]
    ordered = s.startswith(("(", "\\begin"))
    s = re.sub(r"\\(begin|end)\{[pb]matrix\}", "", s).replace("\\\\", ",").strip("(){},")
    m = re.fullmatch(r"(.+)\\pm(.+)", s)
    if m and "," not in s:
        return sorted([f"{m[1]}+{m[2]}", f"{m[1]}-{m[2]}"])
    s = re.sub(r"(?<![\\\w])(-?\d+)/(\d+)", lambda k: ("-" if k[1][0] == "-" else "") + f"\\frac{{{k[1].lstrip('-')}}}{{{k[2]}}}", s)
    p = [re.sub(r"\\frac(\d)(\d)", r"\\frac{\1}{\2}", x) for x in s.split(",") if x]
    return p if ordered else sorted(p)


def suspicious(r):
    """Graded wrong or unparsed, but the gold answer seems to be in the final text."""
    if r["correct"] == 1:
        return None
    g, b = parts(r["gold"]), [x for x in boxes(r["final"]) if x]
    if r["answer"] and parts(r["answer"]) == g:
        return "same answer in another notation"
    split = list(dict.fromkeys(y for x in b for y in parts(x)))     # in the order written, repeats dropped
    if len(g) > 1 and len(b) > 1 and (split == g or (not r["gold"].startswith(("(", "\\begin")) and sorted(split) == g)):
        return "answer split over several boxes"
    if any(parts(x) == g for x in b):
        return "gold answer is in an earlier box"
    if r["correct"] is None and r["answer"] and len(r["answer"]) > 1:
        return "grader could not read the answer"
    return None


THIN = Font(name="Arial", size=10)
HEAD = PatternFill("solid", fgColor="D9E1F2")
EDIT = PatternFill("solid", fgColor="FFFF00")


def sheet(wb, title, cols, rows, edit):
    """cols = [(header, width)]; every cell is stored as text so Excel cannot turn 3/2 into a date."""
    ws = wb.create_sheet(title)
    for j, (h, w) in enumerate(cols, 1):
        c = ws.cell(1, j, h)
        c.font, c.fill = Font(name="Arial", size=10, bold=True), EDIT if h in edit else HEAD
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[get_column_letter(j)].width = w
    for i, row in enumerate(rows, 2):
        for j, (h, _) in enumerate(cols, 1):
            c = ws.cell(i, j)
            v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(row.get(h, "")))
            if v:
                c.value, c.data_type = v, "s"
            c.number_format, c.font = "@", THIN
            c.alignment = Alignment(wrap_text=True, vertical="top")
            if h in edit:
                c.fill = EDIT
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    dv = DataValidation(type="list", formula1='"1,0,?"', allow_blank=True, showErrorMessage=True,
                        errorTitle="Code", error="Use 1, 0 or ?")
    ws.add_data_validation(dv)
    k = get_column_letter([h for h, _ in cols].index(edit[0]) + 1)
    dv.add(f"{k}2:{k}{len(rows) + 1}")


def readme(wb, lines):
    ws = wb.active
    ws.title = "Read me"
    ws.column_dimensions["A"].width = 120
    for i, t in enumerate(lines, 1):
        c = ws.cell(i, 1)
        c.value, c.data_type = t, "s"
        c.font = Font(name="Arial", size=14 if i == 1 else 10, bold=i == 1 or t.isupper())
        c.alignment = Alignment(wrap_text=True, vertical="top")


RULES = [
    "HOW TO CODE", "Fill in only the yellow columns. Code = 1, 0 or ?",
    "1 = the model's final answer means the same as the gold answer. 0 = it does not, or there is no final answer. ? = cannot decide, to discuss.",
    "Judge the final answer only, not the reasoning. Read final_text: the model may have answered in several boxes or after the first box.",
    "Formatting does not matter: 1/2 = 0.5 = \\frac{1}{2}; missing units, degree signs or 'x =' are fine; order does not matter for a set of solutions, but it does for points, tuples and vectors.",
    "A missing number base (4210 instead of 4210_5) counts as 1. An incomplete set of solutions, or a wrong bracket on an interval, counts as 0.",
    "If the text gives two different final answers, take the last one it commits to. Use 'comment' for anything unusual.",
    "Do not look in key.csv before finishing: it shows what the automatic grader decided.",
    "EXAMPLE", "gold_answer: 3, 5, 7   |   final_text: The final answer is \\boxed{3}, \\boxed{5}, \\boxed{7}.   |   code: 1   |   comment: three boxes",
]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", default="runs/full")
    ap.add_argument("--items", default="data/items/items.parquet")
    ap.add_argument("--out", default="handcheck")
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--force", action="store_true", help="overwrite existing sheets, including any codes in them")
    a = ap.parse_args()
    out = Path(a.out)
    if list(out.glob("coder_*.xlsx")) and not a.force:
        sys.exit(f"{out}/coder_*.xlsx already exist; --force overwrites them and any codes inside")
    out.mkdir(exist_ok=True)
    rng = random.Random(a.seed)
    items = pd.read_parquet(a.items).set_index("item_id")

    R = []
    for f in sorted(glob.glob(f"{a.runs}/*/samples_shard*.jsonl")):
        for line in open(f):
            r = json.loads(line)
            r["gold"] = str(items.at[r["item_id"], "answer"]).strip()
            r["verdict"] = {1: "correct", 0: "wrong", None: "unparsed"}[r["correct"]]
            r["end"] = "forced" if r["status"] == "forced" else "finished"
            r["final"] = final_text(r)
            R.append(r)

    # ---- 150 blind rows ----
    cells = defaultdict(list)
    for r in R:
        cells[("all", "any", "unparsed") if r["verdict"] == "unparsed" else (r["model"], r["end"], r["verdict"])].append(r)
    S = []
    for key in sorted(cells):
        n = {"correct": N_CORRECT, "wrong": N_WRONG, "unparsed": N_UNPARSED}[key[2]]
        for r in rng.sample(cells[key], n):
            S.append({**r, "cell_population": len(cells[key]), "cell_sampled": n})
    rng.shuffle(S)
    for i, r in enumerate(S, 1):
        r["check_id"] = f"H{i:03d}"
    both = {r["check_id"] for v, n in B_ROWS.items() for r in rng.sample([r for r in S if r["verdict"] == v], n)}

    def problem(i):
        if items.at[i, "source"].endswith("MATH-500"):
            return items.at[i, "problem"]
        return f"(AIME, answer is an integer 0-999. Text: huggingface.co/datasets/{items.at[i, 'source']})"

    def blind(r):
        t = r["final"]
        return {"check_id": r["check_id"], "item_id": r["item_id"], "problem": problem(r["item_id"]), "gold_answer": r["gold"],
                "final_text": ("[...] " if len(t) > TAIL else "") + t[-TAIL:], "all_boxes": "\n".join(boxes(t))}
    sample_cols = [("check_id", 9), ("item_id", 18), ("problem", 50), ("gold_answer", 22), ("final_text", 60),
                   ("all_boxes", 25), ("code", 8), ("comment", 30)]

    # ---- every answer where Math-Verify says correct but the strings differ ----
    D = defaultdict(Counter)
    strings_equal_wrong = 0
    for r in R:
        same = r["answer"] is not None and r["answer"].strip() == r["gold"]
        strings_equal_wrong += same and r["correct"] != 1
        if r["correct"] == 1 and not same:
            D[r["item_id"], r["answer"].strip()][r["model"]] += 1
    assert strings_equal_wrong == 0, "also list the opposite disagreement"
    dis = [{"item_id": i, "gold_answer": items.at[i, "answer"], "model_answer": ans, "n_traces": sum(c.values()),
            "only_formatting": "yes" if norm(ans) == norm(str(items.at[i, "answer"])) else "no"} for (i, ans), c in D.items()]
    dis.sort(key=lambda d: (d["only_formatting"], -d["n_traces"], d["item_id"], d["model_answer"]))
    for i, d in enumerate(dis, 1):
        d["check_id"] = f"D{i:03d}"

    # ---- graded wrong, but probably right ----
    M = defaultdict(list)
    for r in R:
        if why := suspicious(r):
            M[r["item_id"], tuple(boxes(r["final"])), why].append(r)
    mis = [{"item_id": i, "gold_answer": v[0]["gold"], "all_boxes": "\n".join(b), "reason": why, "n_traces": len(v),
            "final_text": v[0]["final"][:TAIL]} for (i, b, why), v in M.items()]
    mis.sort(key=lambda d: (d["reason"], -d["n_traces"], d["item_id"], d["all_boxes"]))
    for i, d in enumerate(mis, 1):
        d["check_id"] = f"M{i:03d}"

    # ---- write ----
    wb = Workbook()
    readme(wb, ["Grading hand check: coder A", "ORDER",
                f"1. Sample: {len(S)} rows, blind. Do this tab first, because the other two reveal the automatic verdict.",
                f"2. Disagreements: {len(dis)} distinct answers that Math-Verify accepted although the text differs from the gold answer. "
                "The ones that differ by more than formatting come first.",
                f"3. Suspected misses: {len(mis)} distinct answers that were graded wrong or unreadable but look right. "
                "Hand-picked by a rule, so they do not enter the error rate.", *RULES])
    sheet(wb, "Sample", sample_cols, [blind(r) for r in S], ["code", "comment"])
    sheet(wb, "Disagreements", [("check_id", 9), ("item_id", 34), ("gold_answer", 45), ("model_answer", 45), ("only_formatting", 12),
                                ("n_traces", 10), ("code", 8), ("comment", 30)], dis, ["code", "comment"])
    sheet(wb, "Suspected misses", [("check_id", 9), ("item_id", 34), ("gold_answer", 30), ("all_boxes", 35), ("final_text", 60),
                                   ("reason", 25), ("n_traces", 10), ("code", 8), ("comment", 30)], mis, ["code", "comment"])
    wb.save(out / "coder_A.xlsx")
    wb = Workbook()
    readme(wb, ["Grading hand check: coder B", "ORDER",
                f"Sample: {len(both)} of coder A's rows. Code them alone, without seeing coder A's file.", *RULES])
    sheet(wb, "Sample", sample_cols, [blind(r) for r in S if r["check_id"] in both], ["code", "comment"])
    wb.save(out / "coder_B.xlsx")

    cols = "check_id model item_id stratum budget sample status end verdict answer cell_population cell_sampled".split()
    with open(out / "key.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(S)
    print(f"sample {len(S)} {dict(Counter((r['verdict'], r['end']) for r in S))}; coder B {len(both)}")
    print(f"disagreements {len(dis)} distinct / {sum(d['n_traces'] for d in dis)} traces; "
          f"beyond formatting {sum(d['only_formatting'] == 'no' for d in dis)}")
    print(f"suspected misses {len(mis)} distinct / {sum(d['n_traces'] for d in mis)} traces", dict(
        sum((Counter({d['reason']: d['n_traces']}) for d in mis), Counter())))


if __name__ == "__main__":
    main()
