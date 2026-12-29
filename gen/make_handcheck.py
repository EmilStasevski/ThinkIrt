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
import argparse, base64, csv, glob, html, itertools, json, random, re, sys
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


ERRORS = [   # (key, label): the main reason a final answer differs from the gold answer
    ("cut_off", "Ran out of budget: still working when stopped, answer missing or a guess"),
    ("misread", "Misread the problem: solved a different question or used a wrong condition"),
    ("wrong_method", "Wrong approach, wrong fact or wrong formula"),
    ("calc_slip", "Calculation or algebra slip in an otherwise good approach"),
    ("missed_cases", "Missing or extra cases / solutions"),
    ("abandoned_right", "Reached the gold answer, then changed or dropped it"),
    ("answer_form", "Right result in the reasoning, final answer written wrongly (rounded, copied wrong, wrong quantity)"),
    ("gold_wrong", "The gold answer looks wrong"),
    ("unclear", "Cannot tell / other (explain in comment)"),
]


def reasoning(r):
    """The model's thinking (text before the final answer), without special tokens, as paragraphs."""
    end = "<|channel|>final" if "gpt-oss" in r["model"] else "</think>"
    j = r["text"].find(end)
    t = r["text"][:j] if j >= 0 else r["text"]
    t = re.sub(r"<[|｜][^<>]{1,40}[|｜]>|</s>|<think>", "", t).strip()
    t = re.sub(r"^analysis(?=\S)", "", t) if "gpt-oss" in r["model"] else t
    return [x.strip() for x in re.split(r"\n\s*\n", t) if x.strip()]


def gold_hits(paras, gold):
    """Numbers (1-based) of the paragraphs that mention the gold answer."""
    g = norm(gold)
    if not g or len(g) > 40:
        return []
    if re.fullmatch(r"-?\d+(\.\d+)?", g):
        pat = re.compile(r"(?<![\d.])" + re.escape(g) + r"(?![\d]|\.\d)")
        return [i for i, x in enumerate(paras, 1) if pat.search(x.replace(",", ""))]
    return [i for i, x in enumerate(paras, 1) if len(g) >= 3 and g in norm(x)]


def balanced(t):
    """True if every maths delimiter in t is closed, so MathJax cannot swallow the following text."""
    t = t.replace("\\\\", "").replace("\\$", "")
    envs = re.findall(r"\\(begin|end)\{(\w+\*?)\}", t)
    return (t.replace("$$", "").count("$") % 2 == 0 and t.count("$$") % 2 == 0
            and t.count("\\[") == t.count("\\]") and t.count("\\(") == t.count("\\)")
            and all(sum(1 if k == "begin" else -1 for k, e in envs if e == n) == 0 for n in {e for _, e in envs}))


def cut(t, head=False):
    """About TAIL characters of t, cut at a line break where all maths delimiters are closed.
    Returns (text, ok); ok = False means no clean cut was found and the text must be shown unrendered."""
    if len(t) <= TAIL:
        return t, balanced(t)
    if head:
        ends = [m.start() for m in re.finditer(r"\n", t) if TAIL // 2 <= m.start() <= 2 * TAIL]
        for e in sorted(ends, key=lambda e: abs(e - TAIL)):
            if balanced(t[:e]):
                return t[:e].rstrip() + "\n[...]", True
        return t[:TAIL] + " [...]", False
    starts = [m.end() for m in re.finditer(r"\n", t) if len(t) - 2 * TAIL <= m.end() <= len(t) - TAIL // 2]
    for s in sorted(starts, key=lambda s: abs(len(t) - s - TAIL)):
        if balanced(t[s:]):
            return "[...]\n" + t[s:].lstrip(), True
    return "[...] " + t[-TAIL:], False


def clean_span(t):
    """(start, end) of the longest stretch of t between line breaks whose maths is balanced."""
    br = [0] + [m.end() for m in re.finditer(r"\n", t)] + [len(t)]
    best = (0, 0)
    for i, a in enumerate(br):
        for b in br[:i:-1]:
            if b - a <= best[1] - best[0]:
                break
            if balanced(t[a:b]):
                best = (a, b)
                break
    return best


def money(t, problem):
    """In money problems, a $ directly before an amount that is not closed right away ($26.52 = ...) is a dollar sign."""
    if "\\$" not in problem:
        return t
    return re.sub(r"(?<![\\\w$])\$(?=\d[\d,]*(\.\d+)?(?![\d.,]*\$))", r"\\$", t)


COMMANDS = ("frac dfrac tfrac sqrt cdot times div pi text mathrm mathbf boxed left right le ge leq geq ne neq approx infty pm mp "
            "alpha beta gamma delta theta lambda mu sigma phi omega Delta Omega begin end circ angle triangle sin cos tan cot sec csc "
            "log ln cup cap in emptyset quad qquad dots ldots cdots vec overline binom displaystyle sum prod int lim "
            "mathbb mathcal operatorname hat bar tilde underline textbf mbox prime perp parallel equiv cong sim propto "
            "Rightarrow rightarrow Leftrightarrow implies iff to mid nmid lfloor rfloor lceil rceil langle rangle "
            "pmatrix bmatrix cases aligned array tau rho epsilon varepsilon eta xi zeta kappa chi psi Pi Sigma Gamma Lambda Theta "
            "lvert rvert vert lVert rVert subset subseteq setminus forall exists neg land lor oplus otimes boldsymbol").split()
DOUBLED_JS = r"(?<!\\)\\\\(?=(" + "|".join(sorted(COMMANDS, key=len, reverse=True)) + r")(?![a-zA-Z]))"
DOUBLED = re.compile(DOUBLED_JS)


def undouble(x):
    """\\\\dfrac -> \\dfrac: some models double every backslash. A real line break before a variable (x\\\\y) is kept."""
    return DOUBLED.sub(r"\\", x)


def tex(x):
    """One answer or box as a TeX snippet that MathJax can render inline."""
    x = undouble(x)
    x = re.sub(r"\\\\\[\d+(pt|em|ex|mm)\]", r"\\\\", x)
    x = re.sub(r"(?<!\\)\$", "", x).replace("\n", " ")
    return re.sub(r"(?<!\\)#", r"\\#", x).strip()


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
            v = row.get(h, "")
            v = "\n".join(v) if isinstance(v, list) else str(v)
            v = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", v)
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
    if "error_type" in edit:
        de = DataValidation(type="list", formula1='"' + ",".join(k for k, _ in ERRORS) + '"', allow_blank=True)
        ws.add_data_validation(de)
        k = get_column_letter([h for h, _ in cols].index("error_type") + 1)
        de.add(f"{k}2:{k}{len(rows) + 1}")


def readme(wb, lines):
    ws = wb.active
    ws.title = "Read me"
    ws.column_dimensions["A"].width = 120
    for i, t in enumerate(lines, 1):
        c = ws.cell(i, 1)
        c.value, c.data_type = t, "s"
        c.font = Font(name="Arial", size=14 if i == 1 else 10, bold=i == 1 or t.isupper() or t.startswith("COMMENT ONLY"),
                      color="C00000" if t.startswith("COMMENT ONLY") else None)
        c.alignment = Alignment(wrap_text=True, vertical="top")


RULES = [
    "HOW TO CODE", "Fill in only the yellow columns. Code = 1, 0 or ?",
    "You are not solving the problem. You only decide: does the model's final answer mean the same as the gold answer?",
    "1 = the final answer means the same as the gold answer. 0 = it does not, or there is no final answer. ? = cannot decide, to discuss.",
    "FIELDS",
    "Colours: 1 = green, 0 = red (needs a reason), ? = yellow. Drawings in problems are shown as the model got them (Asymptote code, drawn for you); never code ? only because of a drawing.",
    "problem: the question (context only). gold_answer: the official correct answer, treat it as the truth (if it looks wrong, still code against it and comment 'gold?').",
    "final_text: what the model wrote after its thinking; [...] = text left out; grey = maths cut off, shown as typed. all_boxes: every \\boxed{} in it, in order.",
    "model_answer (Disagreements only): the answer the grader read and accepted as correct although it is written differently from the gold answer.",
    "Final answer = what the model finally commits to: usually the last box; several boxes can together be one answer; if the text later changes the answer, take the last one; no box but a clear 'The answer is ...' counts.",
    "RULES",
    "Formatting does not matter: 1/2 = 0.5 = \\frac{1}{2}; missing units, degree signs or 'x =' are fine; a missing number base (4210 instead of 4210_5) is fine.",
    "Equivalent forms count (2\\sqrt{2} = \\sqrt{8}). A rounded decimal for an exact value does not (0.333 vs 1/3 = 0).",
    "Sets of solutions: order does not matter, but all solutions and no extra ones. Points, tuples, vectors: order matters. Intervals: brackets matter.",
    "COMMENT ONLY FOR 0: write a comment only when you code 0 (the model's answer differs from the gold answer): a few words on what is wrong. For 1 no comment is needed. For ? a few words on why you are unsure.",
    "If you code 0: choose the main reason why the model is wrong, give the paragraph (¶) of the first wrong step in Model reasoning, and add a few words in the comment on what exactly is wrong. No comment needed for cut_off and abandoned_right (reason + ¶ say it all); required for gold_wrong and unclear. No need to solve the problem.",
    "Do not look in key.csv before finishing: it shows what the automatic grader decided. Full guide with examples: handcheck/README.md.",
    "EXAMPLE", "gold_answer: 3, 5, 7   |   final_text: The final answer is \\boxed{3}, \\boxed{5}, \\boxed{7}.   |   code: 1   |   comment: none needed",
]

PERSON_README = """# Hand check: person {p}

{n} rows: {Sample} in *Sample*, {Disagreements} in *Disagreements*, {Suspected} in *Suspected misses*.
Full guide with field meanings, rules and examples: [../README.md](../README.md#how-to-check-a-row-step-by-step).

## Getting started
1. Download this folder (or the whole repository) and open **`check.html`** in a browser. The maths is rendered there.
2. Work through the parts in order: *Sample* first (blind), then *Disagreements*, then *Suspected misses*.
   The later two reveal what the automatic grader decided.

## For every row
1. **`gold_answer`**: the official correct answer. Treat it as the truth.
2. **Find the model's final answer**: the answer it finally commits to, usually the last box in **`all_boxes`**.
   Check the end of **`final_text`**: several boxes may together be one answer, or the model may change its mind after a box.
   In *Disagreements* the answer is given as **`model_answer`**.
3. **Compare**: same mathematical meaning? Formatting does not matter (`1/2` = `0.5` = `\\frac{{1}}{{2}}`, `x = 3` = `3`);
   a missing or extra solution, a wrong order in a point, a wrong interval bracket or a rounded decimal does.
4. **Click 1, 0 or ?**: 1 = same as gold, 0 = different or no final answer, ? = unsure (a few words why).
   **A comment is needed ONLY when you code 0** (model answer differs from gold). For 1: no comment, just move on.
   `problem` is context only: you don't need to solve it. Click **source** under a text if the maths looks odd.
5. **If you coded 0, find out why** (the most important part): in the orange box choose the main reason and give the ¶ number
   of the first wrong step in **Model reasoning** (bottom of the card; ★ = paragraphs mentioning the gold answer). In the comment
   add **a few words** on what exactly is wrong ("used perimeter instead of area"). **No comment needed** for `cut_off` and
   `abandoned_right` (reason + ¶ say it all); **required** for `gold_wrong` and `unclear`. You don't need to solve the problem. Work backwards: stopped at the budget? gold answer ★ reached and dropped? where does the wrong
   value first appear? Problems with a drawing show it, plus the Asymptote code the model actually read. Reasons and tips: [../README.md](../README.md#how-to-find-the-error-in-the-models-reasoning).

## When done
First check the bar at the bottom of the page: it must say **0 not coded** and show no red rows. Use
**next not coded ›** / **next red ›** (or **list**, which links every open row) to find what is left: open rows carry an
orange *not coded yet* tag, zeros without a reason a red *0 without reason* tag. Then press **Download codes.csv** and put the file into this folder, or commit it. Your codes are kept in the browser
in the meantime, also after closing it. Most rows are also coded by one other person, so don't compare notes until
both of you are finished.

The same problem can appear in several rows of *Disagreements* / *Suspected misses* (e.g. three rows with the same vector):
each row is a different **way of writing** the answer, which the grader reads separately. Intended: check, code 1, move on.

Already coded with an older version of `check.html`? Codes are kept by row ID, which did not change: open the new
page in the same browser and they are there. In another browser, press **Download codes.csv** on the old page and
**Import codes.csv** on the new one.

Prefer a spreadsheet? Code the yellow column of `codes.xlsx` instead (rules in its *Read me* tab; the reasoning is only
in `check.html`). Use one of the two, not both.
"""


MATH = ("gold_answer", "model_answer", "all_boxes")   # shown rendered and as source
TEXT = ("problem", "final_text")                      # rendered, with the source one click away
SOURCES = ("Problem texts: MATH-500 (HuggingFaceH4/MATH-500, from Hendrycks et al. 2021, MIT licence); AIME 2024 "
           "(HuggingFaceH4/aime_2024); AIME 2025 and 2026 (MathArena/aime_2025, MathArena/aime_2026, CC BY-NC-SA 4.0). "
           "Drawings (Asymptote / TikZ code in the problem) are drawn from that code; the code is under each drawing.")


FIGURE = re.compile(r"\[asy\](.*?)\[/asy\]|(\\begin\{tikzpicture\}.*?\\end\{tikzpicture\})", re.S)   # as in render_diagrams.py


def diagrams(items, folder):
    """{item_id: [(svg as data URI, asy code), ...]} for the drawings made by gen/render_diagrams.py."""
    out = {}
    for i, t in items["problem"].items():
        for k, m in enumerate(FIGURE.finditer(str(t))):
            code, kind = (m[1], "Asymptote") if m[1] is not None else (m[2], "TikZ")
            f = Path(folder, f"{i}_{k}.svg")
            uri = "data:image/svg+xml;base64," + base64.b64encode(f.read_bytes()).decode() if f.exists() else ""
            out.setdefault(i, []).append((uri, code.strip(), kind))
    return out


def html_page(p, tabs, diag={}):
    """One self-contained page: rendered maths (MathJax), 1 / 0 / ? buttons, error diagnosis for 0 codes,
    the model's reasoning with numbered paragraphs, codes kept in localStorage, CSV download and import."""
    esc = lambda t: html.escape(str(t or ""))
    opts = '<option value="">main reason: choose</option>' + "".join(f'<option value="{k}">{esc(v)}</option>' for k, v in ERRORS)
    parts = []
    for t, rows, cols in tabs:
        note = " (do this first: blind)" if t == "Sample" else " (do after Sample: these rows reveal the automatic verdict)"
        parts.append(f'<h2 id="{esc(t)}">{esc(t)}: {len(rows)} rows<small>{note}</small></h2>')
        for r in rows:
            def show(h):
                v = r.get(h)
                if h in MATH:
                    v = v if isinstance(v, list) else [v]
                    return "<br>".join(f'<span class="m">${esc(tex(str(x)))}$</span><code class="mathjax_ignore">{esc(x)}</code>'
                                       for x in v if str(x).strip())
                if h == "problem" and r["item_id"] in diag:
                    figs = diag[r["item_id"]]
                    pieces = re.split(r"\[diagram (\d+), drawn in check.html\]", str(v))
                    out = []
                    for j, x in enumerate(pieces):
                        if j % 2:
                            uri, code, kind = figs[int(x) - 1]
                            img = f'<img src="{uri}" alt="diagram">' if uri else "[diagram could not be drawn]"
                            out.append(f'<div class="fig">{img}<details><summary>{kind} code (this is what the model saw)</summary>'
                                       f'<div class="mathjax_ignore src">{esc(code)}</div></details></div>')
                        else:
                            out.append(esc(undouble(x)))
                    return "".join(out) + (f'<details><summary>source</summary><div class="mathjax_ignore src">{esc(v)}</div></details>')
                if h in TEXT:
                    v = str(v)
                    a, b = (0, len(v)) if balanced(v) else clean_span(v)
                    raw = lambda t: f'<span class="mathjax_ignore src">{esc(t)}</span>' if t.strip() else esc(t)
                    note = "" if (a, b) == (0, len(v)) else '<div class="warn">Grey parts are shown as source: their maths is cut off.</div>'
                    return (f'{note}<div>{raw(v[:a])}{esc(undouble(v[a:b]))}{raw(v[b:])}</div>'
                            f'<details><summary>source</summary><div class="mathjax_ignore src">{esc(v)}</div></details>')
                return esc(v)
            fields = "".join(f'<div class="f"><b>{esc(h)}</b><div class="v">{show(h)}</div></div>'
                             for h, _ in cols if h not in ("check_id", "code", "comment", "error_type", "where") and r.get(h))
            rs = ""
            if r.get("reasoning"):
                P, hits = r["reasoning"], set(r.get("gold_hits", []))
                first = f"first in ¶{min(hits)}, in {len(hits)} paragraphs" if hits else "never"
                lis = "".join(f'<li{" class=hit" if i in hits else ""}>{esc(x)}</li>' for i, x in enumerate(P, 1))
                rs = (f'<details class="rs"><summary><b>Model reasoning</b>: {len(P)} paragraphs, {r["think_tokens"]:,} thinking tokens'
                      f'{", stopped at the budget" if r.get("cut") else ""}. Gold answer mentioned: {first} (marked ★).</summary>'
                      f'<div class="tools"><button onclick="rm(this)">Render maths</button> <button onclick="jump(this,1)">next ★</button>'
                      f' <button onclick="jump(this,0)">last ¶</button></div><ol class="mathjax_ignore src">{lis}</ol></details>')
            why = (f'<div class="diag">Why is the model wrong? <select>{opts}</select>'
                    f'<input class="where" placeholder="where: ¶ number(s) of the first wrong step">'
                    f'<span style="font-size:.85em;color:#a40"> + in the comment a few words on what is wrong (not needed for cut_off / abandoned_right)</span></div>')
            parts.append(f'<div class="card" id="c-{esc(r["check_id"])}" data-id="{esc(r["check_id"])}"><div class="hd"><span>{esc(r["check_id"])} <span class="tag"></span></span>'
                         f'<span class="btns"><button class="b1">1</button><button class="b0">0</button><button class="bq">?</button>'
                         f'<input class="cm" placeholder="if 0: briefly why the model is wrong"></span></div>{why}{fields}{rs}</div>')
    rules = "".join(f"<li>{esc(x)}</li>" for x in RULES[1:] if not x.isupper() and "yellow" not in x)
    errs = "".join(f"<li><b>{k}</b>: {esc(v)}</li>" for k, v in ERRORS)
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Hand check person {p}</title>
<script>MathJax={{loader:{{load:['[tex]/noerrors']}},tex:{{packages:{{'[+]':['noerrors']}},processEscapes:true,
 inlineMath:[['$','$'],['\\\\(','\\\\)']],displayMath:[['$$','$$'],['\\\\[','\\\\]']]}}}};</script>
<script src="https://cdn.jsdelivr.net/npm/mathjax@3/es5/tex-chtml.js" async></script>
<style>body{{font-family:Arial,sans-serif;max-width:1000px;margin:auto;padding:0 1em 6em}}
.card{{border:1px solid #ccc;border-radius:6px;margin:1em 0;padding:.6em}} .card.done{{border-color:#2a2;background:#f5fff5}}
.card.done.zero{{border-color:#c22;background:#fff2f2}} .card.unsure{{border-color:#d90;background:#fffbea}}
.card.todo{{border-color:#c22;border-width:2px;background:#fff2f2}}
.fig{{margin:.5em 0}} .fig img{{max-width:360px;max-height:320px;background:#fff;border:1px solid #eee;padding:4px}}
.hd{{font-weight:bold;display:flex;justify-content:space-between;position:sticky;top:0;background:inherit;z-index:2}}
.f{{margin:.4em 0}} .f b{{font-size:.8em;color:#555}} .v{{white-space:pre-wrap}} mjx-container[display=true]{{overflow-x:auto;overflow-y:hidden;max-width:100%}} code{{color:#888;font-size:.8em;margin-left:1em;white-space:pre-wrap}}
.src{{font-family:monospace;font-size:.85em;color:#333;background:#f6f6f6}} .warn{{color:#b60;font-size:.8em}}
details summary{{font-size:.75em;color:#888;cursor:pointer}} .m{{display:inline-block;min-width:4em}}
.rs{{margin-top:.6em;border-top:1px dashed #ccc;padding-top:.4em}} .rs>summary{{font-size:.85em;color:#333}}
.rs ol{{position:relative;white-space:pre-wrap;max-height:70vh;overflow-y:auto;padding-left:3.5em;font-size:.85em}} .rs li{{margin:.4em 0}}
.rs li::marker{{color:#888;content:"¶" counter(list-item) "  "}} .rs li.hit{{background:#fff3b0}} .rs li.hit::marker{{content:"★¶" counter(list-item) "  ";color:#b60}}
.tools button{{width:auto;font-size:.8em}} .diag{{display:none;margin:.4em 0;padding:.4em;background:#fff0e0;font-size:.9em}}
.card.zero .diag{{display:block}} .diag select{{max-width:28em}} .diag .where{{width:22em}}
button{{width:2.5em;margin-left:.3em}} button.on{{background:#2a2;color:#fff}} button.b0.on{{background:#c22}} button.bq.on{{background:#d90}}
input{{margin-left:.5em;width:16em}} input.cm{{width:24em}}
#bar{{position:fixed;bottom:0;left:0;right:0;background:#eee;padding:.5em;text-align:center;z-index:3}}
.tag{{font-size:.75em;font-weight:bold;padding:1px 6px;border-radius:8px;margin-left:.5em}} .tag.nc{{background:#ffe2b8;color:#8a4b00}} .tag.nr{{background:#c22;color:#fff}}
.card.flash{{outline:3px solid #36f}} #tl{{max-height:40vh;overflow-y:auto;text-align:left;background:#fff;border:1px solid #ccc;padding:.4em;margin-top:.4em}}
#tl a{{display:inline-block;margin:2px 4px;padding:1px 5px;border-radius:4px;text-decoration:none;font-size:.85em}} #tl a.nc{{background:#ffe2b8;color:#8a4b00}} #tl a.nr{{background:#c22;color:#fff}}
#tl h4{{margin:.3em 0}} small{{font-weight:normal;color:#777;margin-left:.5em}}</style>
</head><body><h1>Grading hand check: person {p}</h1><ul>{rules}</ul>
<p style="font-size:1.15em;border:2px solid #c60;padding:.5em;background:#fff8ee"><b>A comment is needed ONLY when you code 0</b>,
i.e. when the model's final answer differs from the gold answer. For <b>1</b> no comment is needed: click and move on.
For <b>?</b> write a few words on why you are unsure.</p>
<p><b>When you code 0, say why the model is wrong.</b> A box appears and the card turns red: choose the main reason, give the paragraph number(s) (¶) of
the first wrong step in the model's reasoning, and in the comment add <b>a few words</b> on what exactly is wrong. <b>No comment needed for cut_off and abandoned_right</b>
(reason + ¶ say it all); <b>required for gold_wrong and unclear</b>. You don't need to solve the problem. Open <i>Model reasoning</i> at the bottom
of the card; paragraphs that mention the gold answer are marked ★. Main reasons:</p><ul>{errs}</ul>
<p><b>Finding what is left:</b> every row not coded yet has an orange <span class="tag nc">not coded yet</span> tag, and every 0 without a
reason a red <span class="tag nr">0 without reason</span> tag. The bar at the bottom counts both; <i>next not coded</i> and <i>next red</i> jump
to the next such row, and <i>list</i> shows links to all of them.</p>
<p>Codes are saved in this browser automatically. Press <b>Download codes.csv</b> when done and put the file into <code>handcheck/person{p}/</code>.</p>
{"".join(parts)}
<p><small>{esc(SOURCES)}</small></p>
<div id="bar"><span id="n"></span> <button style="width:auto" onclick="go('nc')">next not coded &#8250;</button>
<button style="width:auto" onclick="go('nr')">next red (0 without reason) &#8250;</button>
<button style="width:auto" onclick="const t=document.getElementById('tl');t.hidden=!t.hidden">list</button>
<button style="width:auto" onclick="dl()">Download codes.csv</button>
<label style="margin-left:1em;font-size:.9em">Import codes.csv <input type="file" accept=".csv" onchange="imp(this.files[0])" style="width:auto"></label><div id="tl" hidden></div></div>
<script>
const K='handcheck-person{p}', S=JSON.parse(localStorage.getItem(K)||'{{}}'), F=['code','comment','error_type','where'];
function save(){{localStorage.setItem(K,JSON.stringify(S));const c=document.querySelectorAll('.card');
 let d=0,z=0;c.forEach(e=>{{const s=S[e.dataset.id];const ok=!!(s&&s.code),zero=ok&&s.code==='0',miss=zero&&!s.error_type;
 e.classList.toggle('done',ok&&!miss);e.classList.toggle('unsure',ok&&s.code==='?');e.classList.toggle('todo',miss);e.classList.toggle('zero',zero);d+=ok?1:0;z+=miss?1:0;
 const g=e.querySelector('.tag');g.className='tag'+(ok?(miss?' nr':''):' nc');g.textContent=ok?(miss?'0 without reason':''):'not coded yet';
 e.querySelectorAll('.btns button').forEach(b=>b.classList.toggle('on',ok&&b.textContent===s.code))}});
 document.getElementById('n').textContent=d+' of '+c.length+' coded, '+(c.length-d)+' not coded'+(z?', '+z+' zeros still without a reason (red)':'');
 let L={{nc:[],nr:[]}};c.forEach(e=>{{const t=e.querySelector('.tag');if(t.classList.contains('nc'))L.nc.push(e.dataset.id);if(t.classList.contains('nr'))L.nr.push(e.dataset.id)}});
 const lk=(k,a)=>a.map(i=>'<a class="'+k+'" href="#c-'+i+'" data-i="'+i+'" onclick="go1(this.dataset.i);return false">'+i+'</a>').join('');
 document.getElementById('tl').innerHTML='<h4>Red: 0 without a reason ('+L.nr.length+')</h4>'+(lk('nr',L.nr)||'none')+
  '<h4>Not coded yet ('+L.nc.length+')</h4>'+(lk('nc',L.nc)||'none, all coded');}}
function go1(i){{const e=document.getElementById('c-'+i);e.scrollIntoView({{block:'start'}});e.classList.add('flash');setTimeout(()=>e.classList.remove('flash'),1500)}}
function go(k){{const c=[...document.querySelectorAll('.card')].filter(e=>e.querySelector('.tag').classList.contains(k));
 if(!c.length){{alert(k==='nc'?'All rows are coded.':'No red rows: every 0 has a reason.');return}}
 const n=c.find(e=>e.getBoundingClientRect().top>5)||c[0];go1(n.dataset.id)}}
function fill(e){{const s=S[e.dataset.id];e.querySelector('.cm').value=s.comment||'';e.querySelector('select').value=s.error_type||'';
 e.querySelector('.where').value=s.where||''}}
document.querySelectorAll('.card').forEach(e=>{{const id=e.dataset.id;S[id]=Object.assign({{code:'',comment:'',error_type:'',where:''}},S[id]);
 e.querySelectorAll('.btns button').forEach(b=>b.onclick=()=>{{S[id].code=S[id].code===b.textContent?'':b.textContent;save()}});
 e.querySelector('.cm').oninput=ev=>{{S[id].comment=ev.target.value;save()}};
 e.querySelector('select').onchange=ev=>{{S[id].error_type=ev.target.value;save()}};
 e.querySelector('.where').oninput=ev=>{{S[id].where=ev.target.value;save()}};fill(e)}});
const DBL=new RegExp({json.dumps(DOUBLED_JS)},'g');
function rm(b){{const o=b.closest('.rs').querySelector('ol');if(o.classList.contains('mathjax_ignore')){{o.querySelectorAll('li').forEach(l=>{{l.textContent=l.dataset.src.replace(DBL,'\\\\')}});o.classList.remove('mathjax_ignore','src');
 MathJax.typesetPromise([o]);b.textContent='Show source'}}else{{o.querySelectorAll('li').forEach(l=>{{l.textContent=l.dataset.src}});
 o.classList.add('mathjax_ignore','src');b.textContent='Render maths'}}}}
document.querySelectorAll('.rs li').forEach(l=>l.dataset.src=l.textContent);
function jump(b,star){{const o=b.closest('.rs').querySelector('ol');const L=[...o.querySelectorAll(star?'li.hit':'li')];if(!L.length)return;
 if(!star){{L[L.length-1].scrollIntoView({{block:'nearest'}});o.scrollTop=o.scrollHeight;return}}
 const i=((+o.dataset.k||0)%L.length);o.dataset.k=i+1;o.scrollTop=L[i].offsetTop-20}}
function dl(){{const q=v=>'"'+String(v||'').replace(/"/g,'""')+'"';let t=['check_id',...F].join(',')+'\\n';
 for(const[k,v]of Object.entries(S))if(v.code||v.comment||v.error_type||v.where)t+=[k,v.code,q(v.comment),v.error_type||'',q(v.where)].join(',')+'\\n';
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([t],{{type:'text/csv'}}));a.download='codes.csv';a.click()}}
function csv(t){{const R=[];let r=[],f='',q=false;for(let i=0;i<t.length;i++){{const c=t[i];
 if(q){{if(c==='"'&&t[i+1]==='"'){{f+='"';i++}}else if(c==='"')q=false;else f+=c}}
 else if(c==='"')q=true;else if(c===','){{r.push(f);f=''}}else if(c==='\\n'||c==='\\r'){{if(c==='\\r'&&t[i+1]==='\\n')i++;r.push(f);R.push(r);r=[];f=''}}else f+=c}}
 if(f||r.length){{r.push(f);R.push(r)}}return R}}
function imp(f){{if(!f)return;f.text().then(t=>{{const R=csv(t),H=R.shift();let n=0;for(const r of R){{const id=r[H.indexOf('check_id')];
 if(!(id in S))continue;F.forEach(k=>{{const j=H.indexOf(k);if(j>=0)S[id][k]=r[j]||''}});n++}}
 document.querySelectorAll('.card').forEach(fill);save();alert(n+' codes imported')}})}}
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
    DIAG = diagrams(items, out / "diagrams")
    missing = sum(not f[0] for v in DIAG.values() for f in v)
    print(f"diagrams: {sum(map(len, DIAG.values()))} in the problems, {missing} not drawn (run gen/render_diagrams.py)")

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
        n = iter(range(1, 99))
        t = FIGURE.sub(lambda m: f"[diagram {next(n)}, drawn in check.html]", str(items.at[i, "problem"])).strip()
        return t + ("\n(AIME: the answer is an integer from 0 to 999.)" if items.at[i, "level"] == 6 else "")

    def blind(r):
        text, ok = cut(money(r["final"], str(items.at[r["item_id"], "problem"])))
        P = reasoning(r)
        return {"check_id": r["check_id"], "item_id": r["item_id"], "problem": problem(r["item_id"]), "gold_answer": r["gold"],
                "final_text": text, "final_text_ok": ok, "all_boxes": boxes(r["final"]), "reasoning": P,
                "gold_hits": gold_hits(P, r["gold"]), "think_tokens": r["think_tokens"], "cut": r["status"] == "forced"}
    sample_cols = [("check_id", 9), ("item_id", 18), ("problem", 50), ("gold_answer", 22), ("final_text", 60),
                   ("all_boxes", 25), ("code", 8), ("comment", 30),
                   ("error_type", 16), ("where", 14)]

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
    mis = [{"item_id": i, "gold_answer": v[0]["gold"], "all_boxes": list(b), "reason": why, "fixed_grader_accepts": fx, "n_traces": len(v),
            "final_text": cut(money(v[0]["final"], str(items.at[i, "problem"])), head=True)[0],
            "reasoning": reasoning(v[0]), "gold_hits": gold_hits(reasoning(v[0]), v[0]["gold"]),
            "think_tokens": v[0]["think_tokens"], "cut": v[0]["status"] == "forced"}
           for (i, b, why, fx), v in M.items()]
    mis.sort(key=lambda d: (d["fixed_grader_accepts"], d["reason"], -d["n_traces"], d["item_id"], "\n".join(d["all_boxes"])))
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
                                    ("code", 8), ("comment", 30), ("error_type", 16), ("where", 14)]),
            ("Suspected misses", mis, [("check_id", 9), ("item_id", 30), ("problem", 50), ("gold_answer", 30), ("all_boxes", 30),
                                       ("final_text", 60), ("code", 8), ("comment", 30), ("error_type", 16), ("where", 14)])]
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
            sheet(wb, t, cols, mine[t], ["code", "comment", "error_type", "where"])
        wb.save(d / "codes.xlsx")
        (d / "check.html").write_text(html_page(p, [(t, mine[t], cols) for t, _, cols in tabs], DIAG))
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
