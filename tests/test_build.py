import hashlib
import json
import re
# Parses only SVGs this repo generated itself in a temp dir (no untrusted XML).
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from tools import build

ROOT = Path(__file__).resolve().parents[1]
PROFILE = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
NUM = json.loads((ROOT / "data" / "numbers.json").read_text(encoding="utf-8"))

# name -> max bytes per variant
EXPECTED = {
    "hero": 120_000,
    "row-fanuc": 60_000,
    "row-crank": 60_000,
    "row-web": 60_000,
    "row-oss": 60_000,
    **{f'talk-{t["slug"]}': 140_000 for t in PROFILE["talks"]},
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


def _title(svg_text):
    return re.search(r"<title>(.*?)</title>", svg_text, re.S).group(1)


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    d = tmp_path_factory.mktemp("assets")
    build.build_all(d)
    return d


def test_build_writes_exactly_the_expected_assets(out):
    names = {p.name for p in out.glob("*.svg")}
    assert names == {f"{n}-{t}.svg" for n in EXPECTED for t in ("light", "dark")}


@pytest.mark.parametrize("name", EXPECTED)
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_asset_parses_and_is_small(out, name, theme):
    p = out / f"{name}-{theme}.svg"
    assert p.stat().st_size <= EXPECTED[name]
    root = ET.parse(p).getroot()
    assert root.tag.endswith("svg")
    assert root.get("viewBox")


@pytest.mark.parametrize("name", EXPECTED)
def test_svg_is_safe_and_self_contained_for_github_img(out, name):
    for theme in ("light", "dark"):
        s = (out / f"{name}-{theme}.svg").read_text(encoding="utf-8")
        low = s.lower()
        assert "<script" not in low and "<foreignobject" not in low
        assert "@import" not in s and "url(http" not in s and "@font-face" not in s
        # every letter is outlined: nothing depends on fonts installed on the viewer
        assert "<text" not in s
        urls = re.findall(r"https?://[^\s\"')]+", s)
        assert all(u.startswith("http://www.w3.org/") for u in urls), urls


@pytest.mark.parametrize("name", EXPECTED)
def test_motion_plays_once_and_respects_reduced_motion(out, name):
    s = (out / f"{name}-light.svg").read_text(encoding="utf-8")
    assert "infinite" not in s and 'repeatCount="indefinite"' not in s
    assert "@keyframes" in s
    assert "prefers-reduced-motion" in s


def test_animated_groups_never_carry_their_own_transform(out):
    # A CSS animation on transform would replace a transform attribute on the same element.
    for p in out.glob("*.svg"):
        for tag in re.findall(r"<[^>]*\bclass=\"[^\"]*\b(?:a|g)\b[^\"]*\"[^>]*>", p.read_text(encoding="utf-8")):
            assert "transform=" not in tag, (p.name, tag)


README_COLUMN_PX = 830  # README width on a desktop profile page


@pytest.mark.parametrize("name", EXPECTED)
def test_text_stays_readable_at_github_width(out, name):
    s = (out / f"{name}-light.svg").read_text(encoding="utf-8")
    vw = float(re.search(r'viewBox="0 0 ([0-9.]+) ', s).group(1))
    shown = README_COLUMN_PX * (0.32 if name.startswith("talk-") else 1.0)
    for scale, inner in re.findall(r'scale\(([0-9.]+) -[0-9.]+\)">(.*?)</g>', s):
        upem = 1000 if 'href="#j' in inner else 2048  # JetBrains Mono / Inter Tight
        px = float(scale) * upem * shown / vw
        assert px >= 9.0, (name, round(px, 2))


@pytest.mark.parametrize("name", EXPECTED)
def test_themes_differ_only_in_colour(out, name):
    a = (out / f"{name}-light.svg").read_text(encoding="utf-8")
    b = (out / f"{name}-dark.svg").read_text(encoding="utf-8")
    strip = lambda s: re.sub(r"#[0-9A-Fa-f]{6}", "#", s)
    assert a != b and strip(a) == strip(b)


def test_palettes_have_the_same_keys():
    keys = [set(p) for p in build.PALETTES.values()]
    assert all(k == keys[0] for k in keys)


def test_no_forbidden_words_in_assets_or_readme(out):
    texts = [_title(p.read_text(encoding="utf-8")) for p in out.glob("*.svg")]
    texts.append((ROOT / "README.md").read_text(encoding="utf-8"))
    texts.append((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
    hits = sorted(t for t in _tokens("\n".join(texts)) if _sha(t) in FORBIDDEN_SHA256)
    assert hits == []


def test_forbidden_filter_catches_a_planted_word():
    assert any(_sha(t) in FORBIDDEN_SHA256 for t in _tokens("Never print the password."))


def test_owner_name_is_left_to_the_sidebar(out):
    # GitHub already shows the name next to the README; the page itself does not repeat it.
    texts = [_title(p.read_text(encoding="utf-8")) for p in out.glob("*.svg")]
    texts.append((ROOT / "README.md").read_text(encoding="utf-8"))
    texts.append((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
    blob = "\n".join(texts).lower()
    # contact handles (LinkedIn URL, e-mail address) are not display text
    blob = re.sub(r"https?://\S+|mailto:\S+|[\w.+-]+@[\w-]+\.[\w.]+", "", blob)
    assert "furkan" not in blob and "şahin" not in blob and "sahin" not in blob


def test_hero_states_the_signature(out):
    s = (out / "hero-light.svg").read_text(encoding="utf-8")
    assert PROFILE["signature"] in _title(s)
    assert " ".join(PROFILE["hero"]["lines"]) == PROFILE["signature"]


def test_sn_fit_reproduces_the_published_moments():
    assert build.sn_moment("forged", 1e6) == pytest.approx(NUM["crank"]["forged"], abs=0.5)
    assert build.sn_moment("cast", 1e6) == pytest.approx(NUM["crank"]["cast"], abs=0.5)
    assert NUM["crank"]["forged"] / NUM["crank"]["cast"] == pytest.approx(NUM["crank"]["ratio"], abs=0.005)


def test_sn_figure_plots_every_test_point(out):
    s = (out / "hero-light.svg").read_text(encoding="utf-8")
    pts = NUM["sn"]["tests"]
    assert len(re.findall(r'data-pt="', s)) == len(pts)
    assert len(re.findall(r'data-pt="runout"', s)) == sum(1 for p in pts if p[4])


def test_rows_follow_the_chosen_order_and_link_targets():
    rows = PROFILE["rows"]
    assert [r["id"] for r in rows] == ["fanuc", "crank", "web", "oss"]
    for r in rows:
        assert r["url"].startswith("https://")


def test_talk_cards_embed_their_still(out):
    talks = PROFILE["talks"]
    assert len(talks) == 3
    for t in talks:
        assert t["url"] == f'https://mematibas42.github.io/{t["slug"]}/'
        for theme in ("light", "dark"):
            s = (out / f'talk-{t["slug"]}-{theme}.svg').read_text(encoding="utf-8")
            assert "data:image/jpeg;base64," in s
            assert t["title"] in _title(s)


def test_text_that_does_not_fit_breaks_the_build(monkeypatch):
    rows = [dict(r) for r in PROFILE["rows"]]
    rows[0]["title"] = "a project title that is much too long to ever fit in the row " * 2
    monkeypatch.setitem(build.PROFILE, "rows", rows)
    with pytest.raises(ValueError):
        build.row(build.PALETTES["light"], rows[0])


def test_every_public_project_repo_has_a_social_preview():
    repos = {s[0] for s in build.SOCIAL}
    talks = {t["slug"] for t in PROFILE["talks"]}
    rows = {r["url"].rsplit("/", 1)[1] for r in PROFILE["rows"] if r["url"].startswith("https://github.com/MematiBas42/")}
    assert talks | rows <= repos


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
    build.build_all(a)
    build.build_all(b)
    for p in a.glob("*.svg"):
        assert p.read_bytes() == (b / p.name).read_bytes()
