import json
import re
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
NUMBERS = json.loads((ROOT / "data" / "numbers.json").read_text(encoding="utf-8"))
PROFILE = json.loads((ROOT / "data" / "profile.json").read_text(encoding="utf-8"))
SN_CSV = "https://raw.githubusercontent.com/MematiBas42/crankshaft-forged-vs-cast/main/calc/williams_table31.csv"


def test_every_local_asset_in_readme_exists():
    refs = re.findall(r'(?:src|srcset)="(assets/[^"]+)"', README)
    assert refs, "README should reference committed assets"
    for r in refs:
        assert (ROOT / r).exists(), r


def test_every_committed_asset_is_used():
    used = set(re.findall(r'(?:src|srcset)="assets/([^"]+)"', README))
    assert {p.name for p in (ROOT / "assets").iterdir()} == used


def test_every_image_has_alt_text():
    for tag in re.findall(r"<img\b[^>]*>", README):
        alt = re.search(r'alt="([^"]*)"', tag)
        assert alt and len(alt.group(1)) >= 8, tag


def test_dark_and_light_sources_come_in_pairs():
    blocks = re.findall(r"<picture>.*?</picture>", README, flags=re.S)
    assert blocks
    for block in blocks:
        dark = re.search(r'media="\(prefers-color-scheme: dark\)" srcset="([^"]+)"', block)
        light = re.search(r'<img[^>]*src="([^"]+)"', block)
        assert dark and light, block
        assert dark.group(1).replace("-dark", "") == light.group(1).replace("-light", "")


def test_links_wrap_pictures_without_whitespace():
    # whitespace inside <a> renders an underlined gap between images
    for a in re.findall(r"<a [^>]*>\s*<picture>.*?</picture>\s*</a>", README, flags=re.S):
        assert re.search(r"<a [^>]*><picture>", a) and a.endswith("</picture></a>"), a


def test_rows_appear_in_order_with_their_links():
    pos = [README.index(f'assets/row-{r["id"]}-light.svg') for r in PROFILE["rows"]]
    assert pos == sorted(pos)
    for r in PROFILE["rows"]:
        assert f'<a href="{r["url"]}"><picture>' in README


def test_contact_line():
    for s in ("https://diesel.engineer", "https://www.linkedin.com/in/furkan-sh", "mailto:f-sahin46@yandex.com"):
        assert s in README


def test_old_sheet_design_is_gone():
    for s in ("robot.gif", "snake", "pendant", "titleblock", "pen-path", "card-"):
        assert s not in README, s
    assert not (ROOT / ".github" / "workflows" / "snake.yml").exists()


def test_no_public_vanity_counts():
    # Public text carries engineering results only: no test/commit/line counts.
    assert not re.search(r"\b\d+\s+(tests?|commits?|lines of code)\b", README, re.I)


def test_merged_pr_list_matches_the_row_figure():
    oss = next(r for r in PROFILE["rows"] if r["id"] == "oss")
    prs = re.findall(r"/pull/\d+", README)
    repos = set(re.findall(r"https://github\.com/([^/\s)]+/[^/\s)]+)/pull/\d+", README))
    assert oss["figure"]["value"] == str(len(prs))
    assert f"{len(repos)} projects" in oss["figure"]["label"].lower()


def _fetch(url):
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            return r.read().decode("utf-8")
    except Exception as e:  # pragma: no cover - offline runs
        pytest.skip(f"network unavailable: {e}")


@pytest.mark.parametrize("item", NUMBERS["checks"], ids=lambda i: i["id"])
def test_numbers_match_their_public_source(item):
    text = _fetch(item["source"])
    if item.get("json_path"):
        value = json.loads(text)
        for key in item["json_path"]:
            value = value[key]
        assert value == pytest.approx(item["value"], abs=item.get("abs", 0))
    else:
        assert item["needle"] in text, (item["needle"], item["source"])


def test_sn_points_are_the_published_test_table():
    rows = set(_fetch(SN_CSV).splitlines())
    for cid, route, ma, nf, runout in NUMBERS["sn"]["tests"]:
        assert any(r.startswith(f"{cid},{route},{ma},{nf},{runout},") for r in rows), cid
