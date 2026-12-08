"""Build every image of the profile README from data/*.json.

    python -m tools.build                # assets/*.svg (light + dark)
    python -m tools.build --social DIR   # 1280x640 social preview PNGs (needs rsvg-convert)

All lettering is single-stroke (tools/strokefont.py, glyphs from fanuc-writer).
Motion is CSS/SMIL inside the SVG, plays once, and is switched off for
prefers-reduced-motion. No script, no external font, no network.
"""

from __future__ import annotations

import argparse
import base64
import datetime as _dt
import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from fanuc_writer import Config, build_robot_points, layout_text, render_ls

from . import strokefont as sf

ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
NUM = json.loads((ROOT / "data" / "numbers.json").read_text(encoding="utf-8"))

# Same keys in both themes: only the colours change.
PALETTES: Dict[str, Dict[str, str]] = {
    "dark": {
        "bg": "#0B1F33", "panel": "#0E2740", "grid": "#7FD6FF", "ink": "#7FD6FF",
        "hi": "#E2F5FF", "mute": "#5E8FB5", "acc": "#FFC20E", "frame": "#3F7099",
        "screen": "#06131F", "bezel": "#E0AA00", "key": "#B88A00",
    },
    "light": {
        "bg": "#F4F1E8", "panel": "#EDE8DA", "grid": "#1B2A4A", "ink": "#1F3A63",
        "hi": "#0F1B33", "mute": "#6A7892", "acc": "#C98A00", "frame": "#8D9AB0",
        "screen": "#FBFAF5", "bezel": "#E8B320", "key": "#C99500",
    },
}

SIZES = {"hero": (1280, 380), "card": (640, 400), "pendant": (1280, 480),
         "titleblock": (1280, 96), "pen-path": (640, 800), "social": (1280, 640),
         "talk": (640, 470)}


# --------------------------------------------------------------------------- svg

class Svg:
    """Tiny string builder. anim=False emits a static drawing (for PNG export)."""

    def __init__(self, w: int, h: int, pal: Dict[str, str], title: str, anim: bool = True):
        self.w, self.h, self.p, self.anim = w, h, pal, anim
        self.title = title
        self.body: List[str] = []

    def add(self, s: str) -> None:
        self.body.append(s)

    def css(self) -> str:
        base = ".k{fill:none;stroke-linecap:round;stroke-linejoin:round}"
        if not self.anim:
            return base
        return base + (
            ".a{animation-timing-function:cubic-bezier(.3,.7,.3,1);animation-fill-mode:both}"
            ".dw{stroke-dasharray:1 1;animation-name:dw}"
            ".fd{animation-name:fd}"
            ".gx{animation-name:gx;transform-box:fill-box;transform-origin:0 50%}"
            ".gy{animation-name:gy;transform-box:fill-box;transform-origin:50% 100%}"
            ".pn{opacity:0;animation-name:pn;animation-timing-function:linear;animation-fill-mode:both}"
            "@keyframes dw{0%{stroke-dashoffset:1;opacity:0}1%{opacity:1}100%{stroke-dashoffset:0;opacity:1}}"
            "@keyframes fd{from{opacity:0}to{opacity:1}}"
            "@keyframes gx{from{transform:scaleX(0)}to{transform:scaleX(1)}}"
            "@keyframes gy{from{transform:scaleY(0)}to{transform:scaleY(1)}}"
            "@keyframes pn{0%{opacity:0}3%{opacity:1}97%{opacity:1}100%{opacity:0}}"
            "@media (prefers-reduced-motion:reduce){*{animation:none!important}.pn{display:none}}"
        )

    def a(self, cls: str, delay: float | None, dur: float, base: str = "") -> str:
        """class (+ animation style) attributes; static drawings keep only `base`."""
        draw = cls == "dw"
        if not self.anim or delay is None:
            return f' class="{base}"' if base else ""
        classes = " ".join(c for c in (base, "a", cls) if c)
        return (f' class="{classes}" style="animation-delay:{delay:.2f}s;animation-duration:{dur:.2f}s"'
                + (' pathLength="1"' if draw else ""))

    def render(self) -> str:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
            f'width="{self.w}" height="{self.h}" role="img">'
            f"<title>{_esc(self.title)}</title><style>{self.css()}</style>"
            + "".join(self.body) + "</svg>\n"
        )


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _n(v: float) -> str:
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def text(svg: Svg, s: str, x: float, y: float, h: float, color: str, sw: float,
         anchor: str = "start", delay: float | None = None, dur: float = 0.5,
         spacing: float = sf.SPACING, opacity: float = 1.0) -> float:
    """Draw a line of single-stroke text; returns its width."""
    w = sf.measure(s, h, spacing)
    x0 = x - w / 2 if anchor == "middle" else x - w if anchor == "end" else x
    strokes, _ = sf.layout(s, x0, y, h, spacing)
    op = f' opacity="{opacity}"' if opacity != 1 else ""
    svg.add(f'<path d="{sf.path_d(strokes)}" stroke="{color}" stroke-width="{_n(sw)}"{op}'
            + svg.a("fd", delay, dur, "k") + "/>")
    return w


def typed(svg: Svg, s: str, x: float, y: float, h: float, color: str, sw: float,
          start: float, step: float, anchor: str = "start", spacing: float = sf.SPACING) -> float:
    """Text that appears glyph by glyph (a typing reveal)."""
    w = sf.measure(s, h, spacing)
    x0 = x - w / 2 if anchor == "middle" else x
    groups = sf.glyph_groups(s, x0, y, h, spacing)
    if not svg.anim:
        text(svg, s, x, y, h, color, sw, anchor, spacing=spacing)
        return w
    out = [f'<g stroke="{color}" stroke-width="{_n(sw)}">']
    for i, g in enumerate(groups):
        out.append(f'<path d="{sf.path_d(g)}"' + svg.a("fd", start + i * step, 0.06, "k") + "/>")
    out.append("</g>")
    svg.add("".join(out))
    return w


def line(svg: Svg, x1, y1, x2, y2, color, sw, delay=None, dur=0.6, dash=None, opacity=1.0):
    extra = f' stroke-dasharray="{dash}"' if dash else ""
    op = f' opacity="{opacity}"' if opacity != 1 else ""
    anim = svg.a("fd" if dash else "dw", delay, dur)
    svg.add(f'<path d="M{_n(x1)} {_n(y1)}L{_n(x2)} {_n(y2)}" stroke="{color}" stroke-width="{_n(sw)}"'
            f' stroke-linecap="round"{extra}{op}{anim}/>')


# ------------------------------------------------------------------ sheet parts

def sheet(svg: Svg, zones: bool = True, delay: float = 0.0, grid_id: str = "g") -> Tuple[float, float, float, float]:
    """Background, drawing grid and frame; returns the inner box (x0, y0, x1, y1)."""
    p, w, h = svg.p, svg.w, svg.h
    o, i = 10, (30 if zones else 18)
    svg.add(
        f'<defs><pattern id="{grid_id}s" width="12" height="12" patternUnits="userSpaceOnUse">'
        f'<path d="M12 0H0V12" fill="none" stroke="{p["grid"]}" stroke-width=".5" opacity=".07"/></pattern>'
        f'<pattern id="{grid_id}l" width="60" height="60" patternUnits="userSpaceOnUse">'
        f'<rect width="60" height="60" fill="url(#{grid_id}s)"/>'
        f'<path d="M60 0H0V60" fill="none" stroke="{p["grid"]}" stroke-width=".8" opacity=".13"/></pattern></defs>'
    )
    svg.add(f'<rect width="{w}" height="{h}" rx="14" fill="{p["bg"]}"/>')
    svg.add(f'<rect x="{o}" y="{o}" width="{w - 2 * o}" height="{h - 2 * o}" fill="url(#{grid_id}l)"'
            + svg.a("fd", delay, 0.8) + "/>")
    # outer and inner frame, drawn as four lines each
    for (m, sw, c) in ((o, 1.0, p["frame"]), (i, 1.8, p["ink"])):
        pts = [(m, m), (w - m, m), (w - m, h - m), (m, h - m), (m, m)]
        d = "M" + "L".join(f"{_n(x)} {_n(y)}" for x, y in pts)
        svg.add(f'<path d="{d}" stroke="{c}" stroke-width="{sw}"' + svg.a("dw", delay + 0.1, 1.1, "k") + "/>")
    if zones:
        cols, rows = 8, max(2, round(h / 120))
        for k in range(1, cols):
            x = o + (w - 2 * o) * k / cols
            line(svg, x, o, x, i, p["frame"], 1)
            line(svg, x, h - o, x, h - i, p["frame"], 1)
        for k in range(cols):
            x = o + (w - 2 * o) * (k + 0.5) / cols
            text(svg, str(k + 1), x, o + 6, 8, p["mute"], 1, "middle")
        for k in range(1, rows):
            y = o + (h - 2 * o) * k / rows
            line(svg, o, y, i, y, p["frame"], 1)
            line(svg, w - o, y, w - i, y, p["frame"], 1)
        for k in range(rows):
            y = o + (h - 2 * o) * (k + 0.5) / rows - 4
            ch = "ABCDEFGH"[k]
            text(svg, ch, (o + i) / 2, y, 8, p["mute"], 1, "middle")
            text(svg, ch, w - (o + i) / 2, y, 8, p["mute"], 1, "middle")
    return (i, i, w - i, h - i)


def crosshair(svg: Svg, x: float, y: float, r: float, color: str, delay=None):
    anim = svg.a("fd", delay, 0.5)
    svg.add(f'<g stroke="{color}" stroke-width="1" fill="none"{anim}>'
            f'<circle cx="{_n(x)}" cy="{_n(y)}" r="{_n(r)}"/>'
            f'<path d="M{_n(x - r * 1.7)} {_n(y)}H{_n(x + r * 1.7)}M{_n(x)} {_n(y - r * 1.7)}V{_n(y + r * 1.7)}"/></g>')


def dimension(svg: Svg, x1: float, x2: float, y: float, ext_to: float, label: str, delay: float):
    p = svg.p
    line(svg, x1, ext_to, x1, y - 8, p["mute"], 1, delay, 0.4)
    line(svg, x2, ext_to, x2, y - 8, p["mute"], 1, delay, 0.4)
    line(svg, x1, y, x2, y, p["mute"], 1, delay + 0.2, 0.7)
    a = 9
    for x, s in ((x1, 1), (x2, -1)):
        svg.add(f'<path d="M{_n(x)} {_n(y)}L{_n(x + s * a)} {_n(y - 3)}L{_n(x + s * a)} {_n(y + 3)}Z" '
                f'fill="{p["mute"]}"' + svg.a("fd", delay + 0.6, 0.3) + "/>")
    tw = sf.measure(label, 11) + 16
    xm = (x1 + x2) / 2
    svg.add(f'<rect x="{_n(xm - tw / 2)}" y="{_n(y - 9)}" width="{_n(tw)}" height="18" fill="{p["bg"]}"'
            + svg.a("fd", delay + 0.6, 0.3) + "/>")
    text(svg, label, xm, y - 5.5, 11, p["hi"], 1.2, "middle", delay + 0.7, 0.4)


# ------------------------------------------------------------- robot pen path

def robot_path(text_: str, h_mm: float = 12.0):
    """fanuc-writer strokes for text_ (mm, y down) and the program for it."""
    cfg = Config(text=text_, start_x_mm=0.0, start_y_mm=0.0, flip_y=False,
                 min_x_mm=-1000, max_x_mm=1000, min_y_mm=-1000, max_y_mm=1000,
                 letter_height_mm=h_mm, character_spacing_mm=h_mm / 2, word_spacing_mm=h_mm * 14 / 12)
    strokes = layout_text(cfg)
    return strokes, cfg


def draw_pen_path(svg: Svg, strokes, ox: float, oy: float, scale: float, color: str, sw: float,
                  start: float, total: float, travel_color: str, pen: bool = True,
                  travel_speedup: float = 4.0) -> float:
    """Animate a robot writing `strokes`: draw moves at speed v, pen-up travel at 4v.

    Returns the end time. The pen marker follows the same schedule with SMIL.
    """
    pts = [[(ox + x * scale, oy + y * scale) for x, y in s] for s in strokes]
    segs = []  # (kind, polyline, length)
    for k, s in enumerate(pts):
        if k:
            segs.append(("t", [pts[k - 1][-1], s[0]], math.dist(pts[k - 1][-1], s[0])))
        segs.append(("d", s, max(sf.length(s), 0.5)))
    cost = sum(L / (travel_speedup if kind == "t" else 1) for kind, _, L in segs)
    t = start
    times = [0.0]
    out_draw, out_trav = [], []
    for kind, s, L in segs:
        dt = total * (L / (travel_speedup if kind == "t" else 1)) / cost
        d = sf.path_d([s])
        if kind == "d":
            out_draw.append(f'<path d="{d}"' + svg.a("dw", t, max(dt, 0.04)) + "/>")
        else:
            out_trav.append(d)
        t += dt
        times.append((t - start) / total)
    if out_trav:
        svg.add(f'<path d="{"".join(out_trav)}" stroke="{travel_color}" stroke-width="1" '
                f'stroke-dasharray="3 5" opacity=".55"' + svg.a("fd", start + total, 0.6, "k") + "/>")
    svg.add(f'<g stroke="{color}" stroke-width="{_n(sw)}" fill="none" stroke-linecap="round" '
            f'stroke-linejoin="round">' + "".join(out_draw) + "</g>")
    if pen and svg.anim:
        # one continuous motion path through every draw and travel segment
        full = [segs[0][1][0]]
        dist = [0.0]
        for _, s, _ in segs:
            for q in s[1:]:
                full.append(q)
                dist.append(dist[-1] + math.dist(full[-2], q))
        # key points at every segment boundary
        bounds, acc = [0.0], 0.0
        for _, s, _ in segs:
            acc += sf.length(s)
            bounds.append(acc)
        totlen = max(dist[-1], 1e-6)
        kp = ";".join(f"{min(b / totlen, 1):.4f}" for b in bounds)
        kt = ";".join(f"{min(x, 1):.4f}" for x in times)
        dpath = "M" + "L".join(f"{_n(x)} {_n(y)}" for x, y in full)
        p = svg.p
        svg.add(
            f'<g class="pn" style="animation-delay:{start - 0.1:.2f}s;animation-duration:{total + 0.4:.2f}s">'
            f'<g><circle r="9" fill="{p["acc"]}" opacity=".18"/><circle r="3.2" fill="{p["acc"]}"/>'
            f'<path d="M-14 0H-6M6 0H14M0 -14V-6M0 6V14" stroke="{p["acc"]}" stroke-width="1.2"/>'
            f'<animateMotion begin="{start:.2f}s" dur="{total:.2f}s" fill="freeze" calcMode="linear" '
            f'keyPoints="{kp}" keyTimes="{kt}" path="{dpath}"/></g></g>'
        )
    return start + total


# --------------------------------------------------------------------- assets

def hero(pal, anim=True) -> str:
    w, h = SIZES["hero"]
    svg = Svg(w, h, pal, f'{PROFILE["name"]}: {PROFILE["subtitle"].title()}. {PROFILE["signature"]}', anim)
    x0, y0, x1, y1 = sheet(svg)
    p = pal
    strokes, _ = robot_path(PROFILE["name"])
    xs = [q[0] for s in strokes for q in s]
    width_mm = max(xs) - min(xs)
    scale = 6.0
    nx = (w - width_mm * scale) / 2
    ny = 120
    dimension(svg, nx, nx + width_mm * scale, 92, ny - 8, f"{width_mm:.1f}", 0.5)
    text(svg, "PEN PATH · fanuc-writer · h 12", x0 + 18, y0 + 14, 9, p["mute"], 1, delay=0.4)
    text(svg, f'DWG {PROFILE["sheet"]["dwg"]}', x1 - 18, y0 + 14, 9, p["mute"], 1, "end", delay=0.4)
    end = draw_pen_path(svg, strokes, nx, ny, scale, p["hi"], 4.2, 0.9, 3.9, p["mute"])
    typed(svg, PROFILE["subtitle"], w / 2, 238, 15, p["acc"], 1.7, end + 0.1, 0.022, "middle", spacing=0.55)
    typed(svg, PROFILE["signature"], w / 2, 280, 16, p["ink"], 1.5, end + 0.7, 0.03, "middle")
    for cx, cy in ((x0 + 26, y1 - 26), (x1 - 26, y1 - 26)):
        crosshair(svg, cx, cy, 6, p["mute"], 0.6)
    text(svg, "MATERIAL: PYTHON + SOLIDWORKS", x0 + 52, y1 - 31, 9, p["mute"], 1, delay=end + 2.5)
    text(svg, "TOLERANCE: CHECKED BY TESTS", x1 - 52, y1 - 31, 9, p["mute"], 1, "end", delay=end + 2.5)
    return svg.render()


def card_frame(svg: Svg, key: str, delay: float = 0.0) -> Tuple[float, float, float, float]:
    c = PROFILE["cards"][key]
    p = svg.p
    box = sheet(svg, zones=False, delay=delay, grid_id="c")
    x0, y0, x1, y1 = box
    # detail callout bubble
    svg.add(f'<circle cx="{x0 + 34}" cy="{y0 + 34}" r="20" fill="none" stroke="{p["acc"]}" stroke-width="2"'
            + svg.a("dw", delay + 0.3, 0.6) + "/>")
    text(svg, c["tag"], x0 + 34, y0 + 26, 16, p["acc"], 2.2, "middle", delay + 0.6)
    text(svg, f'DETAIL {c["tag"]} · {c["kicker"]}', x0 + 68, y0 + 16, 10, p["mute"], 1.1,
         delay=delay + 0.5, spacing=0.5)
    text(svg, c["title"], x0 + 68, y0 + 34, 19, p["hi"], 1.9, delay=delay + 0.6)
    line(svg, x0 + 14, y1 - 40, x1 - 14, y1 - 40, p["frame"], 1, delay + 0.4, 0.8)
    if c.get("foot"):
        text(svg, c["foot"], x0 + 18, y1 - 27, 11, p["mute"], 1.2, delay=delay + 1.0)
    return box


def card_shop(pal, anim=True) -> str:
    w, h = SIZES["card"]
    c = PROFILE["cards"]["shop"]
    svg = Svg(w, h, pal, f'fanuc-writer: {c["line"]}', anim)
    x0, y0, x1, y1 = card_frame(svg, "shop")
    p = pal
    text(svg, c["line"], x0 + 18, y0 + 76, 11, p["ink"], 1.2, delay=0.9)
    strokes, cfg = robot_path("FURKAN")
    xs = [q[0] for s in strokes for q in s]
    scale = (x1 - x0 - 60) / (max(xs) - min(xs))
    scale = min(scale, 4.2)
    wpx = (max(xs) - min(xs)) * scale
    ox = (w - wpx) / 2
    end = draw_pen_path(svg, strokes, ox, y0 + 108, scale, p["hi"], 3, 1.2, 2.6, p["mute"])
    # the real program lines the tool writes for that path
    pts = build_robot_points(strokes, Config(**{**cfg.__dict__, "z_draw_mm": 75.0, "z_safe_mm": 85.0}))
    ls = render_ls("FURKAN", pts, cfg).splitlines()
    body = ls[ls.index("/MN") + 1:]
    shown = [" ".join(l.split()).rstrip(";").strip() for l in body[1:7]]
    yy = y0 + 178
    for k, m in enumerate(shown):
        col = p["mute"] if "!" in m else p["ink"]
        text(svg, m, x0 + 26, yy + k * 19, 11, col, 1.2, delay=end + 0.1 + k * 0.16, dur=0.25)
    text(svg, "FURKAN.LS", x1 - 24, yy, 12, p["acc"], 1.5, "end", delay=end)
    return svg.render()


def card_analysis(pal, anim=True) -> str:
    w, h = SIZES["card"]
    c = PROFILE["cards"]["analysis"]
    n = NUM["crank"]
    svg = Svg(w, h, pal, f'Crankshaft study: forged steel {n["forged"]} N·m vs cast ductile iron '
                         f'{n["cast"]} N·m at 10^6 cycles, ratio {n["ratio"]}×', anim)
    x0, y0, x1, y1 = card_frame(svg, "analysis")
    p = pal
    text(svg, c["line"], x0 + 18, y0 + 76, 11, p["ink"], 1.2, delay=0.9)
    svg.add(f'<defs><pattern id="h1" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            f'<path d="M0 0V7" stroke="{p["acc"]}" stroke-width="1.6"/></pattern>'
            f'<pattern id="h2" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">'
            f'<path d="M0 0V7" stroke="{p["ink"]}" stroke-width="1.2"/></pattern></defs>')
    ax, aw, top = x0 + 22, 470, y0 + 112
    sx = aw / 520.0
    rows = [("FORGED STEEL", n["forged"], n["forged_ci"], "h1", p["acc"], 1.1),
            ("CAST DUCTILE IRON", n["cast"], n["cast_ci"], "h2", p["ink"], 1.6)]
    for k, (lab, v, ci, pat, col, d) in enumerate(rows):
        y = top + k * 64
        text(svg, lab, ax, y, 10, p["mute"], 1.1, delay=d - 0.2, spacing=0.5)
        svg.add(f'<rect x="{ax}" y="{y + 16}" width="{_n(v * sx)}" height="24" fill="url(#{pat})" '
                f'stroke="{col}" stroke-width="1.6"' + svg.a("gx", d, 1.1) + "/>")
        lo, hi = ci
        yc = y + 28
        line(svg, ax + lo * sx, yc, ax + hi * sx, yc, p["hi"], 1.4, d + 1.0, 0.4)
        line(svg, ax + lo * sx, yc - 7, ax + lo * sx, yc + 7, p["hi"], 1.4, d + 1.2, 0.2)
        line(svg, ax + hi * sx, yc - 7, ax + hi * sx, yc + 7, p["hi"], 1.4, d + 1.2, 0.2)
        text(svg, f"{v} N·m", ax + hi * sx + 12, y + 21, 13, p["hi"], 1.5, delay=d + 1.1)
    # axis
    ya = top + 128
    line(svg, ax, ya, ax + aw, ya, p["frame"], 1, 0.9, 0.8)
    for v in range(0, 501, 100):
        line(svg, ax + v * sx, ya, ax + v * sx, ya + 5, p["frame"], 1)
        text(svg, str(v), ax + v * sx, ya + 9, 8, p["mute"], 1, "middle")
    text(svg, f'ratio {n["ratio"]}×', x1 - 22, y1 - 80, 22, p["acc"], 2.2, "end", delay=2.6)
    return svg.render()


def card_decision(pal, anim=True) -> str:
    w, h = SIZES["card"]
    c = PROFILE["cards"]["decision"]
    n = NUM["ahp"]
    svg = Svg(w, h, pal, f'AHP talk: power iteration converges in 4 steps; consistency ratio '
                         f'{n["cr_good"]} against a {n["cr_bad"]} first draft (limit {n["cr_limit"]})', anim)
    x0, y0, x1, y1 = card_frame(svg, "decision")
    p = pal
    text(svg, c["line"], x0 + 18, y0 + 76, 11, p["ink"], 1.2, delay=0.9)
    # left: |Δ| per iteration on a log axis
    px0, py0, pw, ph = x0 + 52, y0 + 122, 230, 140
    text(svg, "POWER ITERATION |Δ|", px0 - 30, py0 - 14, 9, p["mute"], 1, delay=1.0, spacing=0.5)
    line(svg, px0, py0, px0, py0 + ph, p["frame"], 1, 1.0, 0.5)
    line(svg, px0, py0 + ph, px0 + pw, py0 + ph, p["frame"], 1, 1.0, 0.5)
    for e in range(0, -6, -1):
        yy = py0 + ph * (-e) / 5
        line(svg, px0 - 4, yy, px0, yy, p["frame"], 1)
        text(svg, f"1e{e}" if e else "1", px0 - 8, yy - 4, 7, p["mute"], 1, "end")
    pts = []
    for k, dlt in enumerate(n["deltas"]):
        x = px0 + 30 + k * (pw - 50) / 3
        y = py0 + ph * (-math.log10(dlt)) / 5
        pts.append((x, y))
        text(svg, str(k + 1), x, py0 + ph + 7, 8, p["mute"], 1, "middle")
    d = "M" + "L".join(f"{_n(x)} {_n(y)}" for x, y in pts)
    svg.add(f'<path d="{d}" stroke="{p["acc"]}" stroke-width="2"' + svg.a("dw", 1.4, 1.4, "k") + "/>")
    for k, (x, y) in enumerate(pts):
        svg.add(f'<circle cx="{_n(x)}" cy="{_n(y)}" r="4" fill="{p["bg"]}" stroke="{p["acc"]}" stroke-width="2"'
                + svg.a("fd", 1.4 + k * 0.35, 0.3) + "/>")
    # right: consistency ratio gauge (vertical), limit 0.10
    gx, gy, gh = x1 - 240, y0 + 122, 140
    text(svg, "CONSISTENCY RATIO", gx - 10, gy - 14, 9, p["mute"], 1, delay=1.0, spacing=0.5)
    vmax = 0.30
    yv = lambda v: gy + gh * (1 - v / vmax)
    svg.add(f'<rect x="{gx}" y="{gy}" width="18" height="{gh}" fill="none" stroke="{p["frame"]}" stroke-width="1"/>')
    svg.add(f'<rect x="{gx}" y="{_n(yv(n["cr_bad"]))}" width="18" height="{_n(gy + gh - yv(n["cr_bad"]))}" '
            f'fill="{p["mute"]}" opacity=".35"' + svg.a("gy", 2.0, 0.9) + "/>")
    svg.add(f'<rect x="{gx}" y="{_n(yv(n["cr_good"]) - 2)}" width="18" height="{_n(gy + gh - yv(n["cr_good"]) + 2)}" '
            f'fill="{p["acc"]}"' + svg.a("gy", 2.8, 0.5) + "/>")
    line(svg, gx - 10, yv(n["cr_limit"]), gx + 30, yv(n["cr_limit"]), p["hi"], 1.4, 2.4, 0.4, dash="4 3")
    text(svg, "limit 0.10", gx + 36, yv(n["cr_limit"]) - 5, 9, p["hi"], 1.1, delay=2.5)
    text(svg, f'first draft {n["cr_bad"]}', gx + 36, yv(n["cr_bad"]) - 5, 9, p["mute"], 1.1, delay=2.4)
    text(svg, f'final {n["cr_good"]}', gx + 36, yv(n["cr_good"]) - 12, 9, p["acc"], 1.3, delay=3.1)
    return svg.render()


def card_software(pal, anim=True) -> str:
    w, h = SIZES["card"]
    c = PROFILE["cards"]["software"]
    svg = Svg(w, h, pal, "Software: " + "; ".join(f"{a}, {b}" for a, b in c["rows"]), anim)
    x0, y0, x1, y1 = card_frame(svg, "software")
    p = pal
    for k, (name, desc) in enumerate(c["rows"]):
        y = y0 + 80 + k * 58
        d = 0.9 + k * 0.35
        bx = x0 + 24
        svg.add(f'<rect x="{bx}" y="{y}" width="16" height="16" rx="2" fill="none" stroke="{p["frame"]}" '
                f'stroke-width="1.2"' + svg.a("fd", d, 0.3) + "/>")
        svg.add(f'<path d="M{bx + 3} {y + 8}L{bx + 7} {y + 12}L{bx + 14} {y + 2}" stroke="{p["acc"]}" '
                f'stroke-width="2.2"' + svg.a("dw", d + 0.25, 0.35, "k") + "/>")
        text(svg, name, bx + 32, y - 1, 15, p["hi"], 1.6, delay=d + 0.1)
        text(svg, desc, bx + 32, y + 22, 10.5, p["mute"], 1.1, delay=d + 0.25)
    return svg.render()


def pendant(pal, anim=True) -> str:
    w, h = SIZES["pendant"]
    pe = PROFILE["pendant"]
    svg = Svg(w, h, pal, "whoami: " + "; ".join(f"{a}: {b}" for a, b in pe["rows"]), anim)
    p = pal
    svg.add(f'<rect width="{w}" height="{h}" rx="14" fill="{p["bg"]}"/>')
    # bezel, screen, soft keys
    svg.add(f'<rect x="14" y="14" width="{w - 28}" height="{h - 28}" rx="26" fill="{p["bezel"]}"/>')
    svg.add(f'<rect x="22" y="22" width="{w - 44}" height="{h - 44}" rx="20" fill="none" stroke="{p["key"]}" stroke-width="2"/>')
    sx0, sy0, sx1, sy1 = 46, 44, w - 46, h - 92
    svg.add(f'<rect x="{sx0}" y="{sy0}" width="{sx1 - sx0}" height="{sy1 - sy0}" rx="8" fill="{p["screen"]}"/>')
    svg.add(f'<rect x="{sx0}" y="{sy0}" width="{sx1 - sx0}" height="26" rx="8" fill="{p["panel"]}"/>')
    text(svg, "TP · PROG WHOAMI · LINE 1/7", sx0 + 16, sy0 + 8, 10, p["mute"], 1.1, spacing=0.5)
    text(svg, "T1 · 100%", sx1 - 16, sy0 + 8, 10, p["acc"], 1.2, "end", spacing=0.5)
    for k in range(5):
        kx = sx0 + 10 + k * ((sx1 - sx0 - 20) / 5)
        kw = (sx1 - sx0 - 20) / 5 - 16
        svg.add(f'<rect x="{_n(kx + 8)}" y="{h - 78}" width="{_n(kw)}" height="34" rx="6" fill="{p["key"]}"/>')
        text(svg, f"F{k + 1}", kx + 8 + kw / 2, h - 67, 11, p["screen"], 1.6, "middle")
    # session
    lx, ly, lh = sx0 + 28, sy0 + 50, 34
    pw = text(svg, pe["prompt"], lx, ly, 16, p["acc"], 1.7, delay=0.3)
    t_cmd = 0.8
    typed(svg, pe["command"], lx + pw + 14, ly, 16, p["hi"], 1.7, t_cmd, 0.09)
    kw = max(sf.measure(k, 14) for k, _ in pe["rows"]) + 34
    t = t_cmd + 0.09 * len(pe["command"]) + 0.35
    for k, (key, val) in enumerate(pe["rows"]):
        y = ly + (k + 1) * lh + 6
        text(svg, key, lx + 18, y, 14, p["ink"], 1.5, delay=t + k * 0.28, dur=0.3)
        text(svg, val, lx + 18 + kw, y, 14, p["hi"], 1.45, delay=t + k * 0.28 + 0.06, dur=0.3)
    y = ly + (len(pe["rows"]) + 1) * lh + 12
    tend = t + len(pe["rows"]) * 0.28 + 0.2
    pw = text(svg, pe["prompt"], lx, y, 16, p["acc"], 1.7, delay=tend)
    svg.add(f'<rect x="{_n(lx + pw + 12)}" y="{_n(y - 1)}" width="10" height="18" fill="{p["hi"]}"'
            + svg.a("fd", tend + 0.1, 0.2) + "/>")
    return svg.render()


def titleblock(pal, rev: str, anim=True) -> str:
    w, h = SIZES["titleblock"]
    s = PROFILE["sheet"]
    svg = Svg(w, h, pal, f'Title block. {s["title"]}, drawing {s["dwg"]}, drawn {s["drawn"]}, '
                         f'checked {s["checked"]}, revision {rev}', anim)
    p = pal
    svg.add(f'<rect width="{w}" height="{h}" rx="10" fill="{p["bg"]}"/>')
    svg.add(f'<rect x="8" y="8" width="{w - 16}" height="{h - 16}" fill="none" stroke="{p["ink"]}" stroke-width="1.8"/>')
    cells = [("TITLE", s["title"], 3.0), ("DWG NO", s["dwg"], 1.3), ("DRAWN", s["drawn"], 1.6),
             ("CHECKED", s["checked"], 1.8), ("SCALE", s["scale"], 0.9), ("SHEET", s["sheet"], 0.9),
             ("REV", rev, 1.9)]
    tot = sum(c[2] for c in cells)
    x = 8.0
    for k, (lab, val, wt) in enumerate(cells):
        cw = (w - 16) * wt / tot
        if k:
            line(svg, x, 8, x, h - 8, p["ink"], 1.2)
        text(svg, lab, x + 12, 20, 8, p["mute"], 1, spacing=0.5)
        vh = min(20.0 if k == 0 else 17.0, (cw - 26) / max(sf.measure(val, 1.0), 1e-6))
        text(svg, val, x + 12, 62 - vh, vh, p["acc"] if lab == "REV" else p["hi"], 1.7)
        x += cw
    return svg.render()


def pen_path(pal, anim=True) -> str:
    """The FURKAN path in the robot's user frame (sits next to the robot clip)."""
    w, h = SIZES["pen-path"]
    svg = Svg(w, h, pal, "fanuc-writer preview of the word FURKAN in the robot user frame, "
                         "with pen-up travel moves dashed", anim)
    x0, y0, x1, y1 = sheet(svg, zones=False, grid_id="p")
    p = pal
    text(svg, "SAME PATH, PLANNED IN CODE", x0 + 22, y0 + 22, 12, p["mute"], 1.2, delay=0.2, spacing=0.5)
    text(svg, "UFRAME 1 · h 12 mm", x0 + 22, y0 + 44, 12, p["ink"], 1.3, delay=0.3)
    strokes, cfg = robot_path("FURKAN")
    xs = [q[0] for s in strokes for q in s]
    scale = (x1 - x0 - 110) / (max(xs) - min(xs))
    ox, oy = x0 + 70, y0 + 210
    # user frame axes at the start point
    line(svg, ox - 30, oy + 12 * scale + 40, ox + 140, oy + 12 * scale + 40, p["acc"], 1.6, 0.4, 0.6)
    line(svg, ox - 30, oy + 12 * scale + 40, ox - 30, oy - 90, p["acc"], 1.6, 0.4, 0.6)
    text(svg, "X", ox + 150, oy + 12 * scale + 33, 12, p["acc"], 1.6, delay=0.9)
    text(svg, "Y", ox - 36, oy - 112, 12, p["acc"], 1.6, delay=0.9)
    end = draw_pen_path(svg, strokes, ox, oy, scale, p["hi"], 4, 1.0, 3.6, p["mute"])
    pts = build_robot_points(strokes, cfg)
    # Z profile of the generated program: pen up (85) / pen down (75) per point
    zx0, zx1, zy, zh = x0 + 60, x1 - 30, y1 - 170, 70
    zs = [q.z for q in pts]
    zlo, zhi = min(zs), max(zs)
    text(svg, "PEN HEIGHT Z PER PROGRAM POINT", x0 + 22, zy - zh - 34, 10, p["mute"], 1.1,
         delay=end, spacing=0.5)
    for zv in (zlo, zhi):
        yy = zy - (zv - zlo) / max(zhi - zlo, 1e-6) * zh
        line(svg, zx0, yy, zx1, yy, p["frame"], 0.8, dash="2 4")
        text(svg, f"{zv:.0f}", zx0 - 10, yy - 5, 10, p["mute"], 1.1, "end")
    step = (zx1 - zx0) / max(len(zs) - 1, 1)
    d, prev = [], None
    for k, zv in enumerate(zs):
        x = zx0 + k * step
        y = zy - (zv - zlo) / max(zhi - zlo, 1e-6) * zh
        if prev is None:
            d.append(f"M{_n(x)} {_n(y)}")
        else:
            d.append(f"L{_n(x)} {_n(prev)}L{_n(x)} {_n(y)}")
        prev = y
    svg.add(f'<path d="{"".join(d)}" stroke="{p["acc"]}" stroke-width="1.8"' + svg.a("dw", end + 0.2, 2.0, "k") + "/>")
    text(svg, f"{len(pts)} points · Z {zlo:.0f} / {zhi:.0f} mm", x0 + 22, y1 - 64, 12, p["ink"], 1.3,
         delay=end + 0.4)
    text(svg, "dashed path = pen up travel", x0 + 22, y1 - 40, 12, p["mute"], 1.2, delay=end + 0.6)
    return svg.render()


def talk_card(pal, talk: Dict[str, str], anim=True) -> str:
    """A framed still of a talk with a play mark; the README links it to GitHub Pages."""
    w, h = SIZES["talk"]
    svg = Svg(w, h, pal, f'Talk: {talk["title"]} ({talk["meta"]}). Click to watch.', anim)
    x0, y0, x1, y1 = sheet(svg, zones=False, grid_id="t")
    p = pal
    text(svg, talk["meta"], x0 + 22, y0 + 16, 11, p["mute"], 1.2, delay=0.3, spacing=0.5)
    th = min(24.0, (x1 - x0 - 64) / sf.measure(talk["title"], 1.0))
    text(svg, talk["title"], x0 + 22, y0 + 38, th, p["hi"], 2.1, delay=0.4)
    img = (ROOT / "data" / "talks" / f'{talk["slug"]}.jpg').read_bytes()
    ix, iy, iw, ih = x0 + 22, y0 + 84, x1 - x0 - 44, (x1 - x0 - 44) * 9 / 16
    svg.add(f'<rect x="{_n(ix - 4)}" y="{_n(iy - 4)}" width="{_n(iw + 8)}" height="{_n(ih + 8)}" fill="none" '
            f'stroke="{p["ink"]}" stroke-width="1.4"' + svg.a("dw", 0.2, 0.9) + "/>")
    svg.add(f'<image x="{_n(ix)}" y="{_n(iy)}" width="{_n(iw)}" height="{_n(ih)}" preserveAspectRatio="xMidYMid slice" '
            f'href="data:image/jpeg;base64,{base64.b64encode(img).decode()}"' + svg.a("fd", 0.6, 0.8) + "/>")
    cx, cy = ix + iw / 2, iy + ih / 2
    svg.add(f'<g{svg.a("fd", 1.2, 0.5)}><circle cx="{_n(cx)}" cy="{_n(cy)}" r="30" fill="{p["bg"]}" opacity=".78"/>'
            f'<circle cx="{_n(cx)}" cy="{_n(cy)}" r="30" fill="none" stroke="{p["acc"]}" stroke-width="2.4"/>'
            f'<path d="M{_n(cx - 9)} {_n(cy - 14)}L{_n(cx + 15)} {_n(cy)}L{_n(cx - 9)} {_n(cy + 14)}Z" fill="{p["acc"]}"/></g>')
    text(svg, "WATCH THE TALK →", x1 - 22, y1 - 26, 11, p["acc"], 1.5, "end", delay=1.4, spacing=0.5)
    return svg.render()


ASSETS = {
    "hero": hero, "card-shop": card_shop, "card-analysis": card_analysis,
    "card-decision": card_decision, "card-software": card_software, "pendant": pendant,
    "pen-path": pen_path,
}


def build_all(out: Path, rev: str | None = None) -> List[Path]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rev = rev or _dt.date.today().isoformat()
    written = []
    for theme, pal in PALETTES.items():
        for name, fn in ASSETS.items():
            p = out / f"{name}-{theme}.svg"
            p.write_text(fn(pal), encoding="utf-8")
            written.append(p)
        p = out / f"titleblock-{theme}.svg"
        p.write_text(titleblock(pal, rev), encoding="utf-8")
        written.append(p)
        for talk in PROFILE.get("talks", []):
            if not (ROOT / "data" / "talks" / f'{talk["slug"]}.jpg').exists():
                continue
            p = out / f'talk-{talk["slug"]}-{theme}.svg'
            p.write_text(talk_card(pal, talk), encoding="utf-8")
            written.append(p)
    return written


# -------------------------------------------------------------- social preview

def social(pal, repo: str, desc: str, card=None) -> str:
    w, h = SIZES["social"]
    svg = Svg(w, h, pal, f"{repo}: {desc}", anim=False)
    x0, y0, x1, y1 = sheet(svg, grid_id="s")
    p = pal
    text(svg, "MematiBas42 /", x0 + 50, y0 + 46, 20, p["mute"], 1.8)
    hh = 54 if sf.measure(repo, 54) < (x1 - x0 - 100) else 40
    text(svg, repo, x0 + 50, y0 + 84, hh, p["hi"], 4.2)
    text(svg, desc, x0 + 50, y0 + 84 + hh + 34, 20, p["ink"], 1.9)
    if card is not None:
        inner = card(pal, anim=False)
        body = inner.split("</style>", 1)[1].rsplit("</svg>", 1)[0]
        # scale the card in, lower right; ids are prefixed to stay unique
        body = body.replace('id="c', 'id="k').replace("url(#c", "url(#k")
        svg.add(f'<g transform="translate({x1 - 640 * 0.86 - 30} {y1 - 400 * 0.86 - 26}) scale(.86)">{body}</g>')
    else:
        text(svg, PROFILE["signature"], x0 + 50, y1 - 70, 15, p["mute"], 1.5)
    return svg.render()


SOCIAL = [
    ("fanuc-writer", "Typed text → single-stroke path → FANUC .LS program", card_shop),
    ("crankshaft-forged-vs-cast", "Forged steel vs cast ductile iron, as reproducible Python", card_analysis),
    ("ahp-four-doors", "AHP and TOPSIS as a 5-minute animated talk", card_decision),
    ("swiftkey-whisper", "Whisper voice typing for Microsoft SwiftKey (LSPosed)", None),
    ("Div-Acer-Manager-Max", "Fan, power and battery control for Acer laptops on Linux", None),
]


def build_social(out: Path) -> List[Path]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise RuntimeError("rsvg-convert is required for social previews")
    pngs = []
    for repo, desc, card in SOCIAL:
        s = out / f"social-{repo}.svg"
        s.write_text(social(PALETTES["dark"], repo, desc, card), encoding="utf-8")
        png = out / f"social-{repo}.png"
        subprocess.run([rsvg, "-w", "1280", "-h", "640", "-o", str(png), str(s)], check=True)
        pngs.append(png)
    return pngs


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=ROOT / "assets")
    ap.add_argument("--rev", default=None, help="revision date for the title block (default: today)")
    ap.add_argument("--social", type=Path, default=None, help="also write social preview PNGs here")
    a = ap.parse_args(argv)
    for p in build_all(a.out, a.rev):
        print(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p, p.stat().st_size)
    if a.social:
        for p in build_social(a.social):
            print(p, p.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
