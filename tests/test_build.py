import hashlib
import re
# Parses only SVGs this repo generated itself in a temp dir (no untrusted XML).
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from tools import build

ROOT = Path(__file__).resolve().parents[1]

# name -> max bytes per variant
EXPECTED = {
    "hero": 160_000,
    "card-shop": 70_000,
    "card-analysis": 70_000,
    "card-decision": 70_000,
    "card-software": 70_000,
    "pendant": 90_000,
    "titleblock": 40_000,
    "pen-path": 40_000,
}

# Words that must never appear in public text (private projects, people, ids).
# Stored as truncated SHA-256 so the list itself does not publish them.
FORBIDDEN_SHA256 = {
    "ffd14945663f3639",
    "bc520fd25b632f3f",
    "8c871c7257c6d609",
    "3ba907eed78da492",
    "e00ade86c2efb8bd",
    "4448064623b3f120",
    "650fbb757e2ff876",
    "1ecf6cb1a8059e8c",
    "12b0d7fdbfcebaac",
    "20f6a33ec836c16b",
    "569ce0c9b28d9457",
    "8a8a072bf086d409",
    "ffcd43ab225623f0",
    "f78ecd3bc4bb29aa",
    "55dc1a155b03e0fa",
    "5e884898da280471",
    "3c469e9d6c5875d3",
}


def _tokens(text):
    out = set()
    for t in re.findall(r"[0-9a-zçğıöşü][0-9a-zçğıöşü.\-]*", text.lower()):
        t = t.strip(".-")
        out.add(t)
        out.update(x for x in re.split(r"[.\-]", t) if x)
    return out


def _sha(t):
    return hashlib.sha256(t.encode()).hexdigest()[:16]


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    d = tmp_path_factory.mktemp("assets")
    build.build_all(d, rev="2026-12-08")
    return d


@pytest.mark.parametrize("name", EXPECTED)
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_asset_exists_parses_and_is_small(out, name, theme):
    p = out / f"{name}-{theme}.svg"
    assert p.exists(), p
    assert p.stat().st_size <= EXPECTED[name]
    root = ET.parse(p).getroot()
    assert root.tag.endswith("svg")
    assert root.get("viewBox")


@pytest.mark.parametrize("name", EXPECTED)
def test_svg_is_safe_for_github_img(out, name):
    for theme in ("light", "dark"):
        s = (out / f"{name}-{theme}.svg").read_text(encoding="utf-8")
        assert "<script" not in s.lower()
        assert "<foreignobject" not in s.lower()
        assert "@import" not in s and "url(http" not in s
        urls = re.findall(r"https?://[^\s\"')]+", s)
        assert all(u.startswith("http://www.w3.org/") for u in urls), urls


@pytest.mark.parametrize("name", EXPECTED)
def test_motion_plays_once_and_respects_reduced_motion(out, name):
    s = (out / f"{name}-dark.svg").read_text(encoding="utf-8")
    assert "infinite" not in s
    assert 'repeatCount="indefinite"' not in s
    if "@keyframes" in s:
        assert "prefers-reduced-motion" in s


def test_themes_differ_only_in_colour(out):
    a = (out / "hero-light.svg").read_text(encoding="utf-8")
    b = (out / "hero-dark.svg").read_text(encoding="utf-8")
    strip = lambda s: re.sub(r"#[0-9A-Fa-f]{6}", "#", s)
    assert a != b and strip(a) == strip(b)


def test_no_forbidden_words_in_assets_or_readme(out):
    # SVG lettering is path data, so the readable text of an asset is its <title>.
    texts = [re.search(r"<title>(.*?)</title>", p.read_text(encoding="utf-8")).group(1)
             for p in out.glob("*.svg")]
    texts.append((ROOT / "README.md").read_text(encoding="utf-8"))
    texts.append((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
    hits = sorted(t for t in _tokens("\n".join(texts)) if _sha(t) in FORBIDDEN_SHA256)
    assert hits == []


def test_forbidden_filter_catches_a_planted_word():
    assert any(_sha(t) in FORBIDDEN_SHA256 for t in _tokens("Never print the password."))


def test_talk_cards_embed_their_frame_and_link_target(out):
    import json
    talks = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))["talks"]
    assert len(talks) == 3
    for t in talks:
        assert (ROOT / "data" / "talks" / f'{t["slug"]}.jpg').exists()
        for theme in ("light", "dark"):
            s = (out / f'talk-{t["slug"]}-{theme}.svg').read_text(encoding="utf-8")
            assert "data:image/jpeg;base64," in s
            assert t["title"] in s  # in <title>
            assert len(s.encode()) <= 160_000
        assert t["url"] == f'https://mematibas42.github.io/{t["slug"]}/'


def test_titleblock_carries_revision_date(out):
    s = (out / "titleblock-dark.svg").read_text(encoding="utf-8")
    assert "<title>" in s and "2026-12-08" in s


def test_social_previews(tmp_path):
    pngs = build.build_social(tmp_path)
    assert len(pngs) >= 3
    for p in pngs:
        with open(p, "rb") as f:
            head = f.read(24)
        assert head[:8] == b"\x89PNG\r\n\x1a\n"
        w = int.from_bytes(head[16:20], "big")
        h = int.from_bytes(head[20:24], "big")
        assert (w, h) == (1280, 640)
        assert p.stat().st_size < 1_000_000


def test_build_is_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    build.build_all(a, rev="2026-12-08")
    build.build_all(b, rev="2026-12-08")
    for p in a.glob("*.svg"):
        assert p.read_bytes() == (b / p.name).read_bytes()
