#!/usr/bin/env python3
"""Build the grading hand check (plan §10) for four people, from the raw traces.

  handcheck/personN/check.html  the rows to check, maths rendered (open in a browser; codes can be entered there and downloaded)
  handcheck/personN/codes.xlsx  the same rows as a spreadsheet, for coding in Excel instead
  handcheck/key.csv             who codes what, and the automatic verdicts. Not to be opened before coding is done

Tabs: Sample (150 blind rows), Disagreements (Math-Verify accepted, text differs from gold), Suspected misses (graded wrong, may be right).
Sample: 8 models x {forced, finished} x {3 graded correct, 5 graded wrong} = 128, plus 22 unparsed answers.
Cross check: every Sample row, every Suspected miss and every Disagreement that differs by more than formatting is coded by two
people, rotating over all 6 pairs; the formatting-only Disagreements are split, one person each.
  uv run --with pandas --with pyarrow --with openpyxl --with "math-verify[antlr4_13_2]==0.9.0" python gen/make_handcheck.py
Refuses to overwrite existing sheets unless --force is given.
"""
import argparse, csv, glob, html, itertools, json, random, re, sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

sys.path.insert(0, str(Path(__file__).parent))
from regrade import extract, new as grade_new

N_CORRECT, N_WRONG, N_UNPARSED = 3, 5, 22          # per model x status cell; unparsed in total
N_PEOPLE = 4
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

PERSON_README = """# Hand check: person {p}

{n} rows: {Sample} in *Sample*, {Disagreements} in *Disagreements*, {Suspected} in *Suspected misses*.

1. Download this folder (or the whole repository) and open **`check.html`** in a browser. The maths is rendered there.
2. Do *Sample* first: the other two parts reveal what the automatic grader decided.
3. For each row choose **1** (the final answer means the same as the gold answer), **0** (it does not) or **?** (to discuss),
   with a comment if useful. Your codes are kept in the browser, also after closing it.
4. When done, press **Download codes.csv** and put the file into this folder, or commit it.

Prefer a spreadsheet? Code the yellow column of `codes.xlsx` instead. Use one of the two, not both.
Rules for coding: see the top of `check.html` or the *Read me* tab of `codes.xlsx`.
Most rows are also coded by one other person, so don't compare notes until both of you are finished.
"""


MATH = ("gold_answer", "model_answer", "all_boxes")   # shown rendered and as source


def html_page(p, tabs):
    """One self-contained page: rendered maths (MathJax), 1 / 0 / ? buttons, codes kept in localStorage, CSV download."""
    esc = lambda t: html.escape(str(t or ""))
    parts = []
    for t, rows, cols in tabs:
        note = " (do this first: blind)" if t == "Sample" else " (do after Sample: these rows reveal the automatic verdict)"
        parts.append(f'<h2 id="{esc(t)}">{esc(t)}: {len(rows)} rows<small>{note}</small></h2>')
        for r in rows:
            show = lambda h: esc(r.get(h)) if h not in MATH else "<br>".join(
                f"${esc(x)}$" + f' <code>{esc(x)}</code>' for x in str(r.get(h)).split("\n") if x.strip())
            fields = "".join(f'<div class="f"><b>{esc(h)}</b><div class="v">{show(h)}</div></div>'
                             for h, _ in cols if h not in ("check_id", "code", "comment") and r.get(h))
            parts.append(f'<div class="card" data-id="{esc(r["check_id"])}"><div class="hd">{esc(r["check_id"])}'
                         f'<span class="btns"><button>1</button><button>0</button><button>?</button>'
                         f'<input placeholder="comment"></span></div>{fields}</div>')
    rules = "".join(f"<li>{esc(x)}</li>" for x in RULES[1:] if not x.isupper() and "yellow" not in x)
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Hand check person {p}</title>
<script>MathJax={{tex:{{inlineMath:[['$','$'],['\\\\(','\\\\)']],displayMath:[['$$','$$'],['\\\\[','\\\\]']]}}}};</script>
<script src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml.js" async></script>
<style>body{{font-family:Arial,sans-serif;max-width:1000px;margin:auto;padding:0 1em 6em}}
.card{{border:1px solid #ccc;border-radius:6px;margin:1em 0;padding:.6em}} .card.done{{border-color:#2a2;background:#f5fff5}}
.hd{{font-weight:bold;display:flex;justify-content:space-between;position:sticky;top:0;background:inherit}}
.f{{margin:.4em 0}} .f b{{font-size:.8em;color:#555}} .v{{white-space:pre-wrap;overflow-x:auto}} code{{color:#888;font-size:.8em;margin-left:1em}}
button{{width:2.5em;margin-left:.3em}} button.on{{background:#2a2;color:#fff}} input{{margin-left:.5em;width:16em}}
#bar{{position:fixed;bottom:0;left:0;right:0;background:#eee;padding:.5em;text-align:center}} small{{font-weight:normal;color:#777;margin-left:.5em}}</style>
</head><body><h1>Grading hand check: person {p}</h1><ul>{rules}</ul>
<p>Codes are saved in this browser automatically. Press <b>Download codes.csv</b> when done and put the file into <code>handcheck/person{p}/</code>.</p>
{"".join(parts)}
<div id="bar"><span id="n"></span> <button style="width:auto" onclick="dl()">Download codes.csv</button></div>
<script>
const K='handcheck-person{p}', S=JSON.parse(localStorage.getItem(K)||'{{}}');
function save(){{localStorage.setItem(K,JSON.stringify(S));const c=document.querySelectorAll('.card');
 let d=0;c.forEach(e=>{{const s=S[e.dataset.id];const ok=s&&s.code;e.classList.toggle('done',!!ok);d+=ok?1:0;
 e.querySelectorAll('button').forEach(b=>b.classList.toggle('on',ok&&b.textContent===s.code))}});
 document.getElementById('n').textContent=d+' of '+c.length+' coded';}}
document.querySelectorAll('.card').forEach(e=>{{const id=e.dataset.id;S[id]=S[id]||{{code:'',comment:''}};
 e.querySelectorAll('button').forEach(b=>b.onclick=()=>{{S[id].code=S[id].code===b.textContent?'':b.textContent;save()}});
 const i=e.querySelector('input');i.value=S[id].comment;i.oninput=()=>{{S[id].comment=i.value;save()}}}});
function dl(){{const q=v=>'"'+String(v).replace(/"/g,'""')+'"';let t='check_id,code,comment\\n';
 for(const[k,v]of Object.entries(S))if(v.code||v.comment)t+=[k,v.code,q(v.comment)].join(',')+'\\n';
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([t],{{type:'text/csv'}}));a.download='codes.csv';a.click()}}
save();
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", default="runs/full")
    ap.add_argument("--items", default="data/items/items.parquet")
    ap.add_argument("--out", default="handcheck")
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--force", action="store_true", help="overwrite existing sheets, including any codes in them")
    a = ap.parse_args()
    out = Path(a.out)
    if list(out.glob("person*/codes.xlsx")) and not a.force:
        sys.exit(f"{out}/person*/codes.xlsx already exist; --force overwrites them and any codes inside")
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
            v = grade_new(extract(r["text"], r["model"]), str(items.at[r["item_id"], "answer"]))
            r["verdict_regraded"] = {1: "correct", 0: "wrong", None: "unparsed"}[v]
            assert not (r["correct"] == 1 and v != 1), "the fix rejects an answer that was accepted: list these too"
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
        fixed = r["correct"] != 1 and r["verdict_regraded"] == "correct"
        if fixed or suspicious(r):
            why = suspicious(r) or "notation the old grader misread"
            M[r["item_id"], tuple(boxes(r["final"])), why, "yes" if fixed else "no"].append(r)
    mis = [{"item_id": i, "gold_answer": v[0]["gold"], "all_boxes": "\n".join(b), "reason": why, "fixed_grader_accepts": fx, "n_traces": len(v),
            "final_text": v[0]["final"][:TAIL]} for (i, b, why, fx), v in M.items()]
    mis.sort(key=lambda d: (d["fixed_grader_accepts"], d["reason"], -d["n_traces"], d["item_id"], d["all_boxes"]))
    for i, d in enumerate(mis, 1):
        d["check_id"] = f"M{i:03d}"

    # ---- assign: every Sample row, every Suspected miss and every non-formatting Disagreement to two people ----
    pairs = list(itertools.combinations(range(1, N_PEOPLE + 1), 2))
    rng.shuffle(pairs)
    double = [r for r in S] + [d for d in dis if d["only_formatting"] == "no"] + mis
    for i, r in enumerate(double):
        r["coders"] = pairs[i % len(pairs)]
    for i, d in enumerate([d for d in dis if d["only_formatting"] == "yes"]):
        d["coders"] = (i % N_PEOPLE + 1,)
    for r in S:
        r.update(blind(r))
    for d in dis + mis:
        d["problem"] = problem(d["item_id"])

    tabs = [("Sample", S, sample_cols),
            ("Disagreements", dis, [("check_id", 9), ("item_id", 30), ("problem", 50), ("gold_answer", 35), ("model_answer", 35),
                                    ("code", 8), ("comment", 30)]),
            ("Suspected misses", mis, [("check_id", 9), ("item_id", 30), ("problem", 50), ("gold_answer", 30), ("all_boxes", 30),
                                       ("final_text", 60), ("code", 8), ("comment", 30)])]
    for p in range(1, N_PEOPLE + 1):
        d = out / f"person{p}"
        d.mkdir(exist_ok=True)
        mine = {t: [r for r in rows if p in r["coders"]] for t, rows, _ in tabs}
        wb = Workbook()
        readme(wb, [f"Grading hand check: person {p}", "ORDER",
                    f"1. Sample: {len(mine['Sample'])} rows, blind. Do this tab first, because the other two reveal the automatic verdict.",
                    f"2. Disagreements: {len(mine['Disagreements'])} answers the grader accepted although the text differs from the gold answer.",
                    f"3. Suspected misses: {len(mine['Suspected misses'])} answers graded wrong that may be right.",
                    "Easier to read: open check.html in a browser (maths rendered). You can code there and download codes.csv, or code here.",
                    "Most rows are also coded by one other person. Do not compare before both are done.", *RULES])
        for t, _, cols in tabs:
            sheet(wb, t, cols, mine[t], ["code", "comment"])
        wb.save(d / "codes.xlsx")
        (d / "check.html").write_text(html_page(p, [(t, mine[t], cols) for t, _, cols in tabs]))
        (d / "README.md").write_text(PERSON_README.format(p=p, n=sum(map(len, mine.values())),
                                                          **{k.split()[0]: len(v) for k, v in mine.items()}))

    cols = ("check_id tab coders model item_id stratum budget sample status end verdict verdict_regraded answer "
            "cell_population cell_sampled only_formatting fixed_grader_accepts n_traces").split()
    with open(out / "key.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for t, rows, _ in tabs:
            for r in rows:
                w.writerow({**r, "tab": t, "coders": ";".join(map(str, r["coders"]))})
    load = Counter(p for _, rows, _ in tabs for r in rows for p in r["coders"])
    print(f"sample {len(S)} {dict(Counter((r['verdict'], r['end']) for r in S))}")
    print(f"disagreements {len(dis)} distinct / {sum(d['n_traces'] for d in dis)} traces; "
          f"beyond formatting {sum(d['only_formatting'] == 'no' for d in dis)}")
    print(f"suspected misses {len(mis)} distinct / {sum(d['n_traces'] for d in mis)} traces")
    print("rows per person", dict(sorted(load.items())))

if __name__ == "__main__":
    main()
