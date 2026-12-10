import re

import pytest

from tools import typeset as ts


@pytest.fixture(scope="module")
def faces():
    return ts.default_faces()


def test_faces_cover_turkish_and_symbols(faces):
    for face in faces.values():
        for ch in "İıŞşĞğÇçÖöÜüÂ·→×³⁶⁷–—ΔâN":
            assert face.has(ch), (face.key, ch)


def test_unknown_glyph_is_an_error_not_a_tofu(faces):
    t = ts.Type(faces)
    with pytest.raises(ValueError):
        t.run("\U0001F600", 0, 0, "text", 20, "#000000")


def test_width_scales_linearly_and_kerning_applies(faces):
    t = ts.Type(faces)
    w100 = t.width("Engineering", "text", 100)
    assert t.width("Engineering", "text", 50) == pytest.approx(w100 / 2, rel=1e-9)
    # "AV" is kerned tighter than the two glyphs set apart
    assert t.width("AV", "bold", 100) < t.width("A", "bold", 100) + t.width("V", "bold", 100)


def test_weight_changes_outline_and_width(faces):
    t = ts.Type(faces)
    assert t.width("software", "bold", 100) != t.width("software", "text", 100)


def test_tracking_adds_space_between_glyphs(faces):
    t = ts.Type(faces)
    s = "ABCD"
    assert t.width(s, "mono", 20, track=0.1) == pytest.approx(t.width(s, "mono", 20) + 3 * 0.1 * 20)


def test_run_is_outlined_and_references_defs(faces):
    t = ts.Type(faces)
    g = t.run("Hello İzmir", 10, 50, "text", 24, "#111111")
    assert "<text" not in g
    ids = set(re.findall(r'href="#([^"]+)"', g))
    defs = t.defs()
    assert ids and all(f'id="{i}"' in defs for i in ids)
    # space has no outline, so no <use> for it
    assert len(re.findall(r"<use ", g)) == 10  # H e l l o İ z m i r


def test_anchor_end_puts_right_edge_at_x(faces):
    t = ts.Type(faces)
    w = t.width("469", "bold", 40)
    g = t.run("469", 300, 50, "bold", 40, "#111111", anchor="end")
    x = float(re.search(r'translate\(([-0-9.]+) ', g).group(1))
    assert x == pytest.approx(300 - w, abs=0.05)


def test_overflow_is_refused(faces):
    t = ts.Type(faces)
    with pytest.raises(ValueError):
        t.run("a line that is far too long for its box", 0, 0, "text", 30, "#000000", max_w=100)


def test_wrap_keeps_every_line_inside_the_width(faces):
    t = ts.Type(faces)
    s = "Forged steel vs cast ductile iron crankshaft as reproducible Python, from CAD to a decision."
    lines = t.wrap(s, "text", 28, 520)
    assert " ".join(lines) == s
    assert len(lines) > 1
    assert all(t.width(l, "text", 28) <= 520 for l in lines)


def test_balanced_wrap_leaves_no_orphan(faces):
    t = ts.Type(faces)
    s = ("Final-year mechanical engineering student at İzmir Kâtip Çelebi University, taught in English. "
         "I design parts in SolidWorks, program FANUC robots with Python, and run fatigue and decision analyses as code.")
    greedy = t.wrap(s, "text", 21, 640)
    bal = t.wrap(s, "text", 21, 640, balance=True)
    assert len(bal) == len(greedy) and " ".join(bal) == s
    widths = [t.width(l, "text", 21) for l in bal]
    assert max(widths) <= 640
    assert min(widths[-1:]) >= 0.5 * max(widths)  # last line is not a stub


def test_output_is_deterministic(faces):
    a, b = ts.Type(faces), ts.Type(faces)
    assert a.run("Kâtip Çelebi", 0, 0, "text", 20, "#000000") == b.run("Kâtip Çelebi", 0, 0, "text", 20, "#000000")
    assert a.defs() == b.defs()
