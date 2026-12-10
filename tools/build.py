"""Build every image of the profile README from data/*.json.

    python -m tools.build                # assets/*.svg (light + dark)
    python -m tools.build --social DIR   # 1280x640 social preview PNGs (needs rsvg-convert)

Editorial data-sheet look: paper ground, Inter Tight + JetBrains Mono (OFL,
outlined by tools/typeset.py), one accent colour, numbers from data/numbers.json.
Motion is CSS inside the SVG, plays once, and is off for prefers-reduced-motion;
the un-animated state is the finished page. No script, font file or network.
"""

from __future__ import annotations

import argparse
import base64
import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Dict, List, Sequence

from .typeset import Type, default_faces

ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
NUM = json.loads((ROOT / "data" / "numbers.json").read_text(encoding="utf-8"))
FACES = default_faces()

# Same keys in both themes: only the colours change.
PALETTES: Dict[str, Dict[str, str]] = {
    "light": {
        "bg": "#F3F1EC", "ink": "#111111", "body": "#3A3833", "mute": "#75716A",
        "rule": "#D3CEC4", "acc": "#E04A00", "track": "#E2DDD3",
    },
    "dark": {
        "bg": "#151513", "ink": "#EDEAE3", "body": "#C4C0B8", "mute": "#8D8980",
        "rule": "#34322E", "acc": "#FF6A2B", "track": "#2B2926",
    },
}

W = 1280
M = 48  # outer margin
SIZES = {"hero": (W, 620), "row": (W, 232), "talk": (480, 400), "social": (1280, 640)}

MONO_TRACK = 0.08
HEAD_TRACK = -0.035

CSS = (
    ".a{animation:up .8s cubic-bezier(.2,.7,.2,1) both}"
    ".f{animation:fd .6s ease-out both}"
    ".d{stroke-dasharray:1 1;animation:dw 1.6s cubic-bezier(.45,0,.2,1) both}"
    ".g{transform-box:fill-box;transform-origin:0 50%;animation:gx 1.1s cubic-bezier(.2,.7,.2,1) both}"
    "@keyframes up{from{opacity:0;transform:translateY(12px)}}"
    "@keyframes fd{from{opacity:0}}"
    "@keyframes dw{from{stroke-dashoffset:1}}"
    "@keyframes gx{from{transform:scaleX(0)}}"
    "@media (prefers-reduced-motion:reduce){.a,.f,.d,.g{animation:none}}"
)


# --------------------------------------------------------------------------- svg

def _n(v: float) -> str:
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Svg:
    """String builder for one image; anim=False gives the static page (PNG export)."""

    def __init__(self, w: int, h: int, pal: Dict[str, str], title: str, anim: bool = True):
        self.w, self.h, self.p, self.anim, self.title = w, h, pal, anim, title
        self.t = Type(FACES)
        self.body: List[str] = []
        self.defs: List[str] = []

    def add(self, s: str) -> None:
        self.body.append(s)

    def a(self, kind: str, delay: float) -> str:
        """Animation attributes for an element without its own transform."""
        if not self.anim:
            return ""
        return f' class="{kind}" style="animation-delay:{delay:.2f}s"'

    def group(self, inner: str, delay: float, kind: str = "a") -> None:
        self.add(f"<g{self.a(kind, delay)}>{inner}</g>" if self.anim else inner)

    def text(self, s, x, y, face, size, color, anchor="start", track=None, max_w=None) -> str:
        if track is None:
            track = MONO_TRACK if face == "mono" else (HEAD_TRACK if face == "bold" and size >= 28 else 0.0)
        return self.t.run(s, x, y, face, size, self.p[color], anchor, track, max_w)

    def width(self, s, face, size, track=None) -> float:
        if track is None:
            track = MONO_TRACK if face == "mono" else (HEAD_TRACK if face == "bold" and size >= 28 else 0.0)
        return self.t.width(s, face, size, track)

    def render(self) -> str:
        css = f"<style>{CSS}</style>" if self.anim else ""
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" '
            f'width="{self.w}" height="{self.h}" role="img">'
            f"<title>{_esc(self.title)}</title>{css}"
            f"<defs>{self.t.defs()}{''.join(self.defs)}</defs>"
            + "".join(self.body) + "</svg>\n"
        )


def card(svg: Svg) -> None:
    svg.add(f'<rect width="{svg.w}" height="{svg.h}" rx="6" fill="{svg.p["bg"]}"/>')


def hline(svg: Svg, x1, x2, y, color, sw=1.0, dash=None) -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<path d="M{_n(x1)} {_n(y)}H{_n(x2)}" stroke="{svg.p[color]}" stroke-width="{_n(sw)}"{d}/>'


def vline(svg: Svg, x, y1, y2, color, sw=1.0, dash=None) -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<path d="M{_n(x)} {_n(y1)}V{_n(y2)}" stroke="{svg.p[color]}" stroke-width="{_n(sw)}"{d}/>'


# --------------------------------------------------------------------- S-N data

def sn_moment(route: str, n: float) -> float:
    """Moment amplitude on the censored component S-N line: M(1e6) (N/1e6)^(1/k)."""
    f = NUM["sn"]["fit"][route]
    return f["m_1e6"] * (n / 1e6) ** (1 / f["k"])


def sn_figure(svg: Svg, x0: float, y0: float, x1: float, y1: float, t0: float) -> None:
    """Fig. 1: tests (points) and censored fits (lines) of both crankshaft routes."""
    p = svg.p
    lo, hi = 3.0, 7.0          # log10 cycles
    mlo, mhi = 250.0, 750.0    # N·m
    X = lambda n: x0 + (math.log10(n) - lo) / (hi - lo) * (x1 - x0)
    Y = lambda m: y1 - (m - mlo) / (mhi - mlo) * (y1 - y0)
    grid = []
    for e in range(3, 8):
        grid.append(vline(svg, X(10 ** e), y0, y1, "rule", 1, "2 4"))
        grid.append(svg.text(f"10{'³⁴⁵⁶⁷'[e - 3]}", X(10 ** e), y1 + 28, "mono", 15, "mute", "middle", 0))
    for m in (300, 500, 700):
        grid.append(hline(svg, x0, x1, Y(m), "rule", 1, "2 4"))
        grid.append(svg.text(str(m), x0 - 10, Y(m) + 5, "mono", 15, "mute", "end", 0))
    grid.append(hline(svg, x0, x1, y1, "mute", 1))
    grid.append(svg.text("MOMENT AMPLITUDE, N·M", x0 - 48, y0 - 22, "mono", 14, "mute"))
    svg.group("".join(grid), t0, "f")

    svg.defs.append(f'<clipPath id="pc"><rect x="{_n(x0)}" y="{_n(y0)}" width="{_n(x1 - x0)}" '
                    f'height="{_n(y1 - y0)}"/></clipPath>')
    for k, (route, col) in enumerate((("forged", "ink"), ("cast", "acc"))):
        pts = [(X(10 ** (lo + i * (hi - lo) / 48)), Y(sn_moment(route, 10 ** (lo + i * (hi - lo) / 48))))
               for i in range(49)]
        d = "M" + "L".join(f"{_n(x)} {_n(y)}" for x, y in pts)
        anim = (f' class="d" pathLength="1" style="animation-delay:{t0 + 0.4 + k * 0.25:.2f}s"'
                if svg.anim else "")
        svg.add(f'<g clip-path="url(#pc)"><path d="{d}" fill="none" stroke="{p[col]}" stroke-width="2.2"'
                f' stroke-linecap="round"{anim}/></g>')

    marks = []
    for i, (cid, route, ma, nf, runout) in enumerate(NUM["sn"]["tests"]):
        x, y = X(nf), Y(ma)
        col = p["ink"] if route == "forged" else p["acc"]
        if runout:
            marks.append(f'<path data-pt="runout" d="M{_n(x - 4)} {_n(y - 5.5)}L{_n(x + 6)} {_n(y)}'
                         f'L{_n(x - 4)} {_n(y + 5.5)}Z" fill="{col}"/>')
        elif route == "forged":
            marks.append(f'<circle data-pt="test" cx="{_n(x)}" cy="{_n(y)}" r="4.5" fill="{p["bg"]}" '
                         f'stroke="{col}" stroke-width="1.6"/>')
        else:
            marks.append(f'<rect data-pt="test" x="{_n(x - 4)}" y="{_n(y - 4)}" width="8" height="8" '
                         f'fill="{p["bg"]}" stroke="{col}" stroke-width="1.6"/>')
    svg.group("".join(marks), t0 + 0.2, "f")

    x6 = X(1e6)
    call = [vline(svg, x6, y0, y1, "mute", 1, "1 3")]
    for route, col in (("forged", "ink"), ("cast", "acc")):
        m = NUM["crank"][route]
        call.append(f'<circle cx="{_n(x6)}" cy="{_n(Y(m))}" r="5" fill="{p[col]}"/>')
        num, lab = str(m), route.upper()
        num_w = svg.width(num, "bold", 24, -0.02)
        if route == "forged":  # "469 FORGED", above its line, flush with the right margin
            y = Y(m) - 14
            lab_w = svg.width(lab, "mono", 14)
            call.append(f'<rect x="{_n(x1 - lab_w - num_w - 14)}" y="{_n(y - 22)}" width="{_n(lab_w + num_w + 14)}" '
                        f'height="26" fill="{p["bg"]}"/>')
            call.append(svg.text(lab, x1, y, "mono", 14, col, "end"))
            call.append(svg.text(num, x1 - lab_w - 8, y, "bold", 24, col, "end", track=-0.02))
        else:  # "CAST 308", below-left of its line, clear of the axis
            x, y = x6 - 12, Y(m) + 14
            lab_w = svg.width(lab, "mono", 14)
            call.append(f'<rect x="{_n(x - num_w - lab_w - 12)}" y="{_n(y - 21)}" width="{_n(num_w + lab_w + 12)}" '
                        f'height="25" fill="{p["bg"]}"/>')
            call.append(svg.text(num, x, y, "bold", 24, col, "end", track=-0.02))
            call.append(svg.text(lab, x - num_w - 8, y, "mono", 14, col, "end"))
    svg.group("".join(call), t0 + 1.6)


# --------------------------------------------------------------------- assets

def hero(pal, anim=True) -> str:
    w, h = SIZES["hero"]
    hp = PROFILE["hero"]
    crank = NUM["crank"]
    svg = Svg(w, h, pal, f'{PROFILE["signature"]} {hp["sub"]} Figure 1: crankshaft S–N data; forged steel '
                         f'{crank["forged"]} N·m vs cast ductile iron {crank["cast"]} N·m at 10^6 cycles.', anim)
    card(svg)
    right = w - M
    svg.group(svg.text(hp["kicker"], M, 62, "mono", 16, "mute")
              + svg.text(hp["place"], right, 62, "mono", 16, "mute", "end")
              + hline(svg, M, right, 84, "ink", 1.5), 0.0, "f")

    # headline: largest size at which every line fits the left column
    col_w = 700
    size = min(74.0, min(col_w / svg.width(ln, "bold", 1, HEAD_TRACK) for ln in hp["lines"]))
    size = math.floor(size)
    lead = size * 1.06
    for k, ln in enumerate(hp["lines"]):
        y = 112 + size * 0.9 + k * lead
        if svg.width(ln, "bold", size) > col_w:
            raise ValueError(f"headline line does not fit: {ln!r}")
        segs = [(ln, "ink")]
        if hp["accent"] in ln.split():
            pre, post = ln.split(hp["accent"], 1)
            segs = [(pre, "ink"), (hp["accent"], "acc"), (post, "ink")]
        parts, x = [], float(M)
        for seg, col in segs:
            if not seg:
                continue
            parts.append(svg.text(seg, x, y, "bold", size, col))
            x += svg.width(seg, "bold", size) + size * HEAD_TRACK  # one tracking gap to the next run
        svg.group("".join(parts), 0.15 + k * 0.12)
    head_end = 112 + size * 0.9 + (len(hp["lines"]) - 1) * lead

    sub = svg.t.wrap(hp["sub"], "text", 22, 660, balance=True)
    sy = head_end + 78
    svg.group("".join(svg.text(ln, M, sy + k * 33, "text", 22, "body", max_w=660) for k, ln in enumerate(sub)),
              0.6)

    fx0, fx1 = 846, right
    sn_figure(svg, fx0, 132, fx1, 362, 0.5)
    svg.group(svg.text(hp["figure"], fx0 - 48, 414, "mono", 14, "mute", max_w=fx1 - fx0 + 48), 0.9, "f")

    rows = []
    for k, (lab, val) in enumerate(hp["facts"]):
        y = 452 + k * 46
        rows.append(hline(svg, fx0 - 48, right, y, "rule"))
        rows.append(svg.text(lab.upper(), fx0 - 48, y + 30, "mono", 14, "mute"))
        rows.append(svg.text(val, right, y + 30, "medium", 20, "ink", "end"))
    svg.group("".join(rows), 0.9)
    return svg.render()


def row(pal, r: Dict, anim=True) -> str:
    w, h = SIZES["row"]
    fig = r["figure"]
    svg = Svg(w, h, pal, f'{r["title"]}: {r["line"]} {fig["value"]} {fig["label"].lower()}.', anim)
    card(svg)
    right = w - M
    tx = 128
    left = (svg.text(r["no"], M, 74, "mono", 16, "acc")
            + svg.text(r["title"], tx, 80, "bold", 40, "ink", max_w=680)
            + svg.text(r["line"], tx, 124, "text", 21, "body", max_w=700)
            + svg.text(r["tag"], tx, 184, "mono", 15, "mute", max_w=680))
    svg.group(left, 0.0)
    num = (svg.text(fig["value"], right, 118, "bold", 92, "ink", "end", track=-0.045, max_w=380)
           + svg.text(fig["label"], right, 156, "mono", 15, "mute", "end", max_w=380))
    svg.group(num, 0.15)
    if r["id"] == "crank":
        c = NUM["crank"]
        bw = 300.0
        bars = []
        for k, (route, col) in enumerate((("forged", "ink"), ("cast", "acc"))):
            y = 175 + k * 18
            v = c[route]
            ww = bw * v / c["forged"]
            bars.append(f'<rect x="{_n(right - bw)}" y="{y}" width="{_n(bw)}" height="6" fill="{pal["track"]}"/>')
            bars.append(f'<rect x="{_n(right - bw)}" y="{y}" width="{_n(ww)}" height="6" fill="{pal[col]}"'
                        f'{svg.a("g", 0.5 + k * 0.15)}/>')
            bars.append(svg.text(f"{route.upper()} {v}", right - bw - 14, y + 9, "mono", 14, "mute", "end"))
        svg.add("".join(bars))
    return svg.render()


def talk_card(pal, talk: Dict[str, str], anim=True) -> str:
    """A still of a talk with title and meta; the README links it to GitHub Pages."""
    w, h = SIZES["talk"]
    svg = Svg(w, h, pal, f'Talk: {talk["title"]} ({talk["meta"].lower()}). Click to watch.', anim)
    card(svg)
    img = (ROOT / "data" / "talks" / f'{talk["slug"]}.jpg').read_bytes()
    ix, iy, iw = 20, 20, w - 40
    ih = round(iw * 9 / 16)
    cid = f'tc{talk["slug"][:3]}'
    svg.defs.append(f'<clipPath id="{cid}"><rect x="{ix}" y="{iy}" width="{iw}" height="{ih}" rx="3"/></clipPath>')
    svg.add(f'<image x="{ix}" y="{iy}" width="{iw}" height="{ih}" preserveAspectRatio="xMidYMid slice" '
            f'clip-path="url(#{cid})" href="data:image/jpeg;base64,{base64.b64encode(img).decode()}"'
            f'{svg.a("f", 0.1)}/>')
    title = svg.t.wrap(talk["title"], "bold", 30, iw, HEAD_TRACK, balance=True)
    ty = iy + ih + 48
    txt = "".join(svg.text(ln, ix, ty + k * 34, "bold", 30, "ink", track=HEAD_TRACK) for k, ln in enumerate(title))
    txt += svg.text(talk["meta"], ix, h - 22, "mono", 17, "mute", track=0.02, max_w=iw - 44)
    cx, cy = ix + iw - 16, h - 28
    txt += (f'<circle cx="{cx}" cy="{cy}" r="16" fill="none" stroke="{pal["ink"]}" stroke-width="1.6"/>'
            f'<path d="M{cx - 5} {cy - 7}L{cx + 8} {cy}L{cx - 5} {cy + 7}Z" fill="{pal["acc"]}"/>')
    svg.group(txt, 0.3)
    return svg.render()


def assets() -> Dict[str, Callable[..., str]]:
    out = {"hero": hero}
    for r in PROFILE["rows"]:
        out[f'row-{r["id"]}'] = (lambda r_: lambda pal, anim=True: row(pal, r_, anim))(r)
    for t in PROFILE["talks"]:
        out[f'talk-{t["slug"]}'] = (lambda t_: lambda pal, anim=True: talk_card(pal, t_, anim))(t)
    return out


def build_all(out: Path) -> List[Path]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for theme, pal in PALETTES.items():
        for name, fn in assets().items():
            p = out / f"{name}-{theme}.svg"
            p.write_text(fn(pal), encoding="utf-8")
            written.append(p)
    return written


# -------------------------------------------------------------- social preview

def social(pal, repo: str, desc: str, figure: Dict[str, str] | None = None) -> str:
    w, h = SIZES["social"]
    svg = Svg(w, h, pal, f"{repo}: {desc}", anim=False)
    svg.add(f'<rect width="{w}" height="{h}" fill="{pal["bg"]}"/>')
    m = 64
    svg.add(svg.text("MEMATIBAS42 /", m, 96, "mono", 20, "mute"))
    svg.add(hline(svg, m, w - m, 122, "ink", 2))
    size = min(96.0, math.floor((w - 2 * m) / svg.width(repo, "bold", 1, HEAD_TRACK)))
    svg.add(svg.text(repo, m, 160 + size * 0.85, "bold", size, "ink", max_w=w - 2 * m))
    y = 160 + size * 0.85 + 78
    for k, ln in enumerate(svg.t.wrap(desc, "text", 34, 760, balance=True)):
        svg.add(svg.text(ln, m, y + k * 46, "text", 34, "body"))
    if figure:
        svg.add(svg.text(figure["value"], w - m, h - 104, "bold", 120, "acc", "end", track=-0.045))
        svg.add(svg.text(figure["label"], w - m, h - 64, "mono", 18, "mute", "end"))
    else:
        svg.add(svg.text(PROFILE["signature"], m, h - 64, "text", 20, "mute", max_w=w - 2 * m))
    return svg.render()


def _row_fig(rid: str):
    return next(r["figure"] for r in PROFILE["rows"] if r["id"] == rid)


SOCIAL = [
    ("fanuc-writer", "Typed text to a single-stroke pen path and a FANUC .LS robot program.", "fanuc"),
    ("crankshaft-forged-vs-cast", "Forged steel vs cast ductile iron crankshaft, from CAD to a decision, as reproducible Python.", "crank"),
    ("ahp-four-doors", "AHP and TOPSIS as a 5-minute animated talk, numbers from tested Python.", None),
    ("copper-free-brake-pads", "The Pad That Lost Its Copper: a 9-minute animated talk on copper-free brake friction materials.", None),
    ("tube-bank-pressure-drop", "Pressure drop and pump power across an in-line tube bank, an animated talk in Turkish.", None),
    ("swiftkey-whisper", "Whisper voice typing for Microsoft SwiftKey (LSPosed module).", None),
    ("Div-Acer-Manager-Max", "Fan, power and battery control for Acer laptops on Linux.", None),
]


def build_social(out: Path) -> List[Path]:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rsvg = shutil.which("rsvg-convert")
    if not rsvg:
        raise RuntimeError("rsvg-convert is required for social previews")
    pngs = []
    for repo, desc, rid in SOCIAL:
        s = out / f"social-{repo}.svg"
        s.write_text(social(PALETTES["light"], repo, desc, _row_fig(rid) if rid else None), encoding="utf-8")
        png = out / f"social-{repo}.png"
        subprocess.run([rsvg, "-w", "1280", "-h", "640", "-o", str(png), str(s)], check=True)
        pngs.append(png)
    return pngs


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=ROOT / "assets")
    ap.add_argument("--social", type=Path, default=None, help="also write social preview PNGs here")
    a = ap.parse_args(argv)
    for p in build_all(a.out):
        print(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p, p.stat().st_size)
    if a.social:
        for p in build_social(a.social):
            print(p, p.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
