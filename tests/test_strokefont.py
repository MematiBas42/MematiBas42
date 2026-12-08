import json
from pathlib import Path

import pytest

from tools import strokefont as sf

ROOT = Path(__file__).resolve().parents[1]


def test_uses_fanuc_writer_glyphs_unchanged():
    from fanuc_writer import GLYPHS

    for ch in "FURKANŞahin":
        assert sf.GLYPHS[ch] == GLYPHS[ch]


@pytest.mark.parametrize("ch", list("@~$·><|[]*×^→—–≈Δ"))
def test_extra_glyphs_exist(ch):
    assert ch in sf.GLYPHS and sf.WIDTHS[ch] > 0


def test_every_character_in_profile_text_is_drawable():
    data = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
    content = "".join(_strings(data))
    missing = sorted({c for c in content if c != " " and c not in sf.GLYPHS})
    assert missing == []


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def test_layout_scales_with_height_and_measures_width():
    s1, w1 = sf.layout("AB", x=0, y=0, h=10)
    s2, w2 = sf.layout("AB", x=0, y=0, h=20)
    assert w2 == pytest.approx(2 * w1)
    assert len(s1) == len(s2) > 0
    # Baseline sits at y + h, cap line at y.
    ys = [p[1] for st in s1 for p in st]
    assert min(ys) == pytest.approx(0) and max(ys) == pytest.approx(10)


def test_unknown_character_raises():
    with pytest.raises(ValueError):
        sf.layout("€", 0, 0, 10)


def test_path_data_is_compact_and_valid():
    strokes, _ = sf.layout("F", 0, 0, 10)
    d = sf.path_d(strokes)
    assert d.startswith("M") and "L" in d
    assert d.count("M") == len(strokes)


def test_stroke_length():
    assert sf.length([(0, 0), (3, 4)]) == pytest.approx(5)
