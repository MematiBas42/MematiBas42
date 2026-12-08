import json
import re
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
NUMBERS = json.loads((ROOT / "data" / "numbers.json").read_text(encoding="utf-8"))


def test_every_local_asset_in_readme_exists():
    refs = re.findall(r'(?:src|srcset)="(assets/[^"]+)"', README)
    assert refs, "README should reference committed assets"
    for r in refs:
        assert (ROOT / r).exists(), r


def test_every_image_has_alt_text():
    for tag in re.findall(r"<img\b[^>]*>", README):
        alt = re.search(r'alt="([^"]*)"', tag)
        assert alt and len(alt.group(1)) >= 8, tag


def test_dark_and_light_sources_come_in_pairs():
    for block in re.findall(r"<picture>.*?</picture>", README, flags=re.S):
        dark = re.search(r'media="\(prefers-color-scheme: dark\)" srcset="([^"]+)"', block)
        light = re.search(r'<img[^>]*src="([^"]+)"', block)
        assert dark and light, block
        assert dark.group(1).replace("-dark", "") == light.group(1).replace("-light", "")


def test_no_public_vanity_counts():
    # Public text carries engineering results only: no test/commit/line counts.
    assert not re.search(r"\b\d+\s+(tests?|commits?|lines of code)\b", README, re.I)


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
