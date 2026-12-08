"""Single-stroke lettering for every SVG in this profile.

The glyphs come from fanuc-writer, the same font the FANUC robot used to write
on paper. Only a few symbols the robot never needed (@, ~, $, arrows...) are
added here, in the same glyph units: y = 0 is the cap line, y = 1 the baseline.
"""

from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple

from fanuc_writer import GLYPHS as _FW_GLYPHS
from fanuc_writer import WIDTHS as _FW_WIDTHS

Point = Tuple[float, float]
Stroke = List[Point]

GLYPHS: Dict[str, List[Stroke]] = {k: [list(s) for s in v] for k, v in _FW_GLYPHS.items()}
WIDTHS: Dict[str, float] = dict(_FW_WIDTHS)


def _add(ch: str, width: float, *strokes: Sequence[Point]) -> None:
    GLYPHS[ch] = [list(s) for s in strokes]
    WIDTHS[ch] = width


_add("@", 1.00,
     [(0.66, 0.66), (0.66, 0.34), (0.42, 0.30), (0.28, 0.44), (0.30, 0.64), (0.46, 0.70), (0.66, 0.58)],
     [(0.66, 0.62), (0.78, 0.72), (0.94, 0.60), (0.96, 0.36), (0.78, 0.10), (0.46, 0.04), (0.14, 0.18),
      (0.02, 0.46), (0.10, 0.80), (0.40, 1.00), (0.74, 0.96)])
_add("~", 0.80, [(0.00, 0.62), (0.16, 0.48), (0.34, 0.52), (0.46, 0.62), (0.64, 0.66), (0.80, 0.52)])
_add("$", 0.80,
     [(0.76, 0.18), (0.58, 0.06), (0.22, 0.06), (0.02, 0.22), (0.04, 0.40), (0.22, 0.50), (0.58, 0.52),
      (0.78, 0.64), (0.78, 0.82), (0.58, 0.94), (0.20, 0.94), (0.00, 0.82)],
     [(0.40, -0.08), (0.40, 1.08)])
_add("·", 0.36, [(0.16, 0.56), (0.20, 0.56)])
_add(">", 0.66, [(0.04, 0.24), (0.62, 0.56), (0.04, 0.88)])
_add("<", 0.66, [(0.62, 0.24), (0.04, 0.56), (0.62, 0.88)])
_add("|", 0.26, [(0.13, -0.10), (0.13, 1.20)])
_add("[", 0.40, [(0.36, -0.04), (0.08, -0.04), (0.08, 1.10), (0.36, 1.10)])
_add("]", 0.40, [(0.04, -0.04), (0.32, -0.04), (0.32, 1.10), (0.04, 1.10)])
_add("*", 0.62, [(0.31, 0.10), (0.31, 0.62)], [(0.06, 0.22), (0.56, 0.50)], [(0.56, 0.22), (0.06, 0.50)])
_add("×", 0.60, [(0.06, 0.32), (0.54, 0.84)], [(0.54, 0.32), (0.06, 0.84)])
_add("^", 0.60, [(0.04, 0.34), (0.30, 0.00), (0.56, 0.34)])
_add("→", 1.10, [(0.00, 0.56), (1.04, 0.56)], [(0.76, 0.34), (1.06, 0.56), (0.76, 0.78)])
_add("—", 1.00, [(0.00, 0.56), (1.00, 0.56)])
_add("–", 0.70, [(0.00, 0.56), (0.70, 0.56)])
_add("Δ", 0.90, [(0.00, 1.00), (0.45, 0.00), (0.90, 1.00), (0.00, 1.00)])
_add("≈", 0.70, [(0.00, 0.42), (0.14, 0.34), (0.34, 0.40), (0.52, 0.48), (0.70, 0.40)],
     [(0.00, 0.70), (0.14, 0.62), (0.34, 0.68), (0.52, 0.76), (0.70, 0.68)])

SPACING = 0.42   # gap between glyphs, in letter heights (fanuc-writer: 6/12 mm)
WORD = 0.80      # word space, in letter heights


def layout(text: str, x: float, y: float, h: float, spacing: float = SPACING,
           word: float = WORD) -> Tuple[List[Stroke], float]:
    """Strokes for one line of text with its cap line at y; returns (strokes, width)."""
    cx = x
    out: List[Stroke] = []
    for i, ch in enumerate(text):
        if ch == " ":
            cx += word * h
            continue
        if ch not in GLYPHS:
            raise ValueError(f"no glyph for {ch!r}")
        out.extend([[(cx + px * h, y + py * h) for px, py in s] for s in GLYPHS[ch]])
        cx += WIDTHS[ch] * h
        if i < len(text) - 1 and text[i + 1] != " ":
            cx += spacing * h
    return out, cx - x


def measure(text: str, h: float, spacing: float = SPACING, word: float = WORD) -> float:
    return layout(text, 0, 0, h, spacing, word)[1]


def glyph_groups(text: str, x: float, y: float, h: float, spacing: float = SPACING,
                 word: float = WORD) -> List[List[Stroke]]:
    """Strokes grouped per visible character (used for typing reveals)."""
    groups: List[List[Stroke]] = []
    cx = x
    for i, ch in enumerate(text):
        if ch == " ":
            cx += word * h
            continue
        groups.append([[(cx + px * h, y + py * h) for px, py in s] for s in GLYPHS[ch]])
        cx += WIDTHS[ch] * h
        if i < len(text) - 1 and text[i + 1] != " ":
            cx += spacing * h
    return groups


def _f(v: float) -> str:
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def path_d(strokes: Sequence[Stroke]) -> str:
    parts = []
    for s in strokes:
        if len(s) == 1:
            s = [s[0], (s[0][0] + 0.01, s[0][1])]
        parts.append("M" + _f(s[0][0]) + " " + _f(s[0][1]) +
                     "".join(f"L{_f(px)} {_f(py)}" for px, py in s[1:]))
    return "".join(parts)


def length(stroke: Sequence[Point]) -> float:
    return sum(math.dist(a, b) for a, b in zip(stroke, stroke[1:]))
