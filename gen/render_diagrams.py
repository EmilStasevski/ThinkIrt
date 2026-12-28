#!/usr/bin/env python3
"""Draw the diagrams in the problems (Asymptote in MATH, TikZ in some AIME problems) as SVG, for the hand-check pages.

The models got the drawing code as text; coders get the drawing plus that code. Output: handcheck/diagrams/<item_id>_<k>.svg,
k counting the drawings of a problem in order (FIGURE below finds them; gen/make_handcheck.py uses the same pattern).
Needs Asymptote (asy), LaTeX with TikZ and dvisvgm on PATH, or ASY=/path/to/asy. Problems without a size command get size(220), as on AoPS.
  uv run --with pandas --with pyarrow python gen/render_diagrams.py
"""
import os, re, subprocess, sys, tempfile
from pathlib import Path

import pandas as pd

ASY = os.environ.get("ASY", "asy")
# AoPS-only helpers some problems use, written as small stand-ins (the originals are not part of Asymptote)
HEAD = "import graph;\n"   # graph also defines Circle(c, r), used by some problems
TRIG = r"""import graph;
void trig_axes(real xleft, real xright, real ybottom, real ytop, real xstep=1, real ystep=1,
               bool useticks=false, bool complexplane=false, bool usegrid=true) {
  if (usegrid) {
    for (real x = xstep*ceil(xleft/xstep); x <= xright + 1e-9; x += xstep) draw((x, ybottom)--(x, ytop), gray(0.85));
    for (real y = ystep*ceil(ybottom/ystep); y <= ytop + 1e-9; y += ystep) draw((xleft, y)--(xright, y), gray(0.85));
  }
  draw((xleft, 0)--(xright, 0), Arrows(6));
  draw((0, ybottom)--(0, ytop), Arrows(6));
}
void rm_trig_labels(real xleft, real xright, real n) {
  for (int k = ceil(xleft); k <= floor(xright); ++k) {
    if (k == 0) continue;
    string s = (k == 1 ? "" : (k == -1 ? "-" : string(k))) + "\pi";
    if (n != 1) s = "\frac{" + s + "}{" + string(n) + "}";
    label("$" + s + "$", (k*pi/n, 0), S, fontsize(9pt));
  }
}
"""

def render(code, out):
    pre = "" if re.search(r"\b(size|unitsize)\s*\(", code) else "size(220);\n"
    with tempfile.TemporaryDirectory() as d:
        Path(d, "TrigMacros.asy").write_text(TRIG)
        for head in (HEAD, ""):
            Path(d, "f.asy").write_text(head + pre + "defaultpen(fontsize(11pt));\n" + code)
            r = subprocess.run([ASY, *os.environ.get("ASY_ARGS", "").split(), "-f", "svg", "-noV", "-o", "f", "f.asy"],
                               cwd=d, capture_output=True, text=True, timeout=180)
            if Path(d, "f.svg").exists():
                out.write_bytes(Path(d, "f.svg").read_bytes())
                return ""
        return (r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "no output"

FIGURE = re.compile(r"\[asy\](.*?)\[/asy\]|(\\begin\{tikzpicture\}.*?\\end\{tikzpicture\})", re.S)
TIKZ = r"""\documentclass[border=4pt]{standalone}
\def\pgfsysdriver{pgfsys-dvisvgm.def}
\usepackage{tikz}
\usetikzlibrary{calc,arrows}
\begin{document}
%s
\end{document}
"""


def render_tikz(code, out):
    with tempfile.TemporaryDirectory() as d:
        Path(d, "f.tex").write_text(TIKZ % code)
        r = subprocess.run(["latex", "-interaction=nonstopmode", "f.tex"], cwd=d, capture_output=True, text=True, timeout=180)
        if not Path(d, "f.dvi").exists():
            return [l for l in r.stdout.splitlines() if l.startswith("!")][:1] or ["latex failed"]
        subprocess.run(["dvisvgm", "--no-fonts", "-o", "f.svg", "f.dvi"], cwd=d, capture_output=True, timeout=180)
        if not Path(d, "f.svg").exists():
            return ["dvisvgm failed"]
        out.write_bytes(Path(d, "f.svg").read_bytes())
    return ""


items = pd.read_parquet("data/items/items.parquet")
out = Path("handcheck/diagrams"); out.mkdir(exist_ok=True)
fails = 0
for _, it in items.iterrows():
    for k, m in enumerate(FIGURE.finditer(str(it.problem))):
        err = render(m[1], out / f"{it.item_id}_{k}.svg") if m[1] is not None else render_tikz(m[2], out / f"{it.item_id}_{k}.svg")
        if err:
            fails += 1
            print("FAILED", it.item_id, k, err)
print(len(list(out.glob("*.svg"))), "diagrams drawn,", fails, "failed")
