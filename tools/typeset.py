"""Outlined typesetting for SVG: HarfBuzz shapes, glyph outlines become <path> defs.

Text in the profile images is drawn as glyph outlines, not <text>, so the result
does not depend on fonts installed on the viewer (GitHub <img>, rsvg, browsers).
Each glyph is defined once per SVG in font units and placed with <use>.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Tuple

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen

FONTS = Path(__file__).resolve().parents[1] / "fonts"


class Face:
    """One variable font at a fixed weight; `key` prefixes its glyph ids."""

    def __init__(self, path: Path, wght: float, key: str):
        self.key = key
        self._face = hb.Face(hb.Blob.from_file_path(str(path)))
        self._font = hb.Font(self._face)
        self._font.set_variations({"wght": wght})
        self.upem = self._face.upem
        self._outline: Dict[int, str] = {}

    def has(self, ch: str) -> bool:
        return self._font.get_nominal_glyph(ord(ch)) is not None

    def shape(self, s: str) -> List[Tuple[int, int, int, int]]:
        """(glyph id, x advance, x offset, y offset) in font units."""
        for ch in s:
            if not ch.isspace() and not self.has(ch):
                raise ValueError(f"{self.key}: no glyph for {ch!r} in {s!r}")
        buf = hb.Buffer()
        buf.add_str(s)
        buf.guess_segment_properties()
        hb.shape(self._font, buf, {"kern": True, "liga": True})
        return [(i.codepoint, p.x_advance, p.x_offset, p.y_offset)
                for i, p in zip(buf.glyph_infos, buf.glyph_positions)]

    def outline(self, gid: int) -> str:
        if gid not in self._outline:
            pen = SVGPathPen(None, ntos=lambda v: str(round(v)))
            self._font.draw_glyph_with_pen(gid, pen)
            self._outline[gid] = pen.getCommands()
        return self._outline[gid]


def default_faces() -> Dict[str, Face]:
    inter, mono = FONTS / "InterTight-VF.ttf", FONTS / "JetBrainsMono-VF.ttf"
    return {
        "text": Face(inter, 400, "r"),
        "medium": Face(inter, 500, "m"),
        "bold": Face(inter, 600, "b"),
        "mono": Face(mono, 400, "j"),
    }


def _n(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


class Type:
    """Typesetter for one SVG document: collects the glyph defs it used."""

    def __init__(self, faces: Dict[str, Face]):
        self.faces = faces
        self._used: Dict[str, str] = {}

    def _glyphs(self, s: str, face: str, track: float):
        f = self.faces[face]
        glyphs = f.shape(s)
        extra = track * f.upem
        out, x = [], 0.0
        for k, (gid, adv, xo, yo) in enumerate(glyphs):
            out.append((gid, x + xo, yo))
            x += adv + (extra if k < len(glyphs) - 1 else 0.0)
        return f, out, x

    def width(self, s: str, face: str, size: float, track: float = 0.0) -> float:
        f, _, units = self._glyphs(s, face, track)
        return units * size / f.upem

    def run(self, s: str, x: float, y: float, face: str, size: float, fill: str,
            anchor: str = "start", track: float = 0.0, max_w: float | None = None) -> str:
        """A line of outlined text with its baseline at y."""
        f, glyphs, units = self._glyphs(s, face, track)
        scale = size / f.upem
        w = units * scale
        if max_w is not None and w > max_w + 1e-6:
            raise ValueError(f"text does not fit ({w:.1f} > {max_w:.1f}): {s!r}")
        x0 = x - w / 2 if anchor == "middle" else x - w if anchor == "end" else x
        uses = []
        for gid, gx, gy in glyphs:
            d = f.outline(gid)
            if not d:
                continue
            gref = f"{f.key}{gid}"
            self._used[gref] = d
            ya = f' y="{_n(gy)}"' if gy else ""
            uses.append(f'<use href="#{gref}" x="{_n(gx)}"{ya}/>')
        return (f'<g fill="{fill}" transform="translate({_n(x0)} {_n(y)}) scale({scale:.5f} -{scale:.5f})">'
                + "".join(uses) + "</g>")

    def wrap(self, s: str, face: str, size: float, max_w: float, track: float = 0.0,
             balance: bool = False) -> List[str]:
        """Greedy line breaks; balance=True narrows the measure as far as the line count
        allows, so the lines come out even and the last one is not a stub."""
        lines = self._greedy(s, face, size, max_w, track)
        if balance and len(lines) > 1:
            lo, hi = max_w / 2, max_w
            for _ in range(24):
                mid = (lo + hi) / 2
                if len(self._greedy(s, face, size, mid, track, check=False)) == len(lines):
                    hi = mid
                else:
                    lo = mid
            lines = self._greedy(s, face, size, hi, track)
        return lines

    def _greedy(self, s: str, face: str, size: float, max_w: float, track: float,
                check: bool = True) -> List[str]:
        lines: List[str] = []
        cur = ""
        for word in s.split():
            trial = f"{cur} {word}" if cur else word
            if cur and self.width(trial, face, size, track) > max_w:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        if cur:
            lines.append(cur)
        for ln in lines if check else ():
            if self.width(ln, face, size, track) > max_w:
                raise ValueError(f"word does not fit: {ln!r}")
        return lines

    def defs(self) -> str:
        return "".join(f'<path id="{k}" d="{d}"/>' for k, d in sorted(self._used.items()))
