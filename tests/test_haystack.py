import random
import re
from pathlib import Path

import pytest
from typer.testing import CliRunner

import claimhawk.cli as cli
from claimhawk.haystack import _money, generate_haystack, parse_scale
from claimhawk.packer import HawkBundle, build_hawk_bundle
from claimhawk.truth import PLANTED, bundle_pages

runner = CliRunner()
CORE_PAGES = {"SPD_2026_Family_Gold.pdf": 95, "EOB_Ledger_2026.pdf": 5, "Itemized_Bill_2026_0891.pdf": 1,
              "AVS_2026_03_18_Pediatrics.pdf": 1}


@pytest.fixture(scope="module")
def scaled(tmp_path_factory) -> tuple[dict, HawkBundle]:
    d = tmp_path_factory.mktemp("scale")
    made = generate_haystack(d, 80_000, seed=7)
    return made, build_hawk_bundle(d)


def test_parse_scale() -> None:
    assert parse_scale("3.3M") == 3_300_000
    assert parse_scale("500k") == 500_000
    assert parse_scale("1,200,000") == 1_200_000
    for bad in ("lots", "-5k", "0"):
        with pytest.raises(ValueError):
            parse_scale(bad)


def test_scaled_archive_keeps_the_planted_documents(scaled) -> None:
    made, bundle = scaled
    pages = bundle_pages(bundle.payload)
    for name, count in CORE_PAGES.items():
        assert pages[name] == count
    assert made["filler_pages"] > 0 and len(pages) == 4 + len(made["files"])
    assert not bundle.stats.skipped


def test_size_estimate_tracks_the_packed_count(scaled) -> None:
    made, bundle = scaled
    assert abs(bundle.stats.total_tokens - made["estimated_tokens"]) / bundle.stats.total_tokens < 0.05


def test_filler_reuses_no_planted_id_or_drawn_amount(scaled) -> None:
    _, bundle = scaled
    filler = re.sub(
        r'<document name="(SPD_2026_Family_Gold|EOB_Ledger_2026|Itemized_Bill_2026_0891|AVS_2026_03_18_Pediatrics)'
        r'\.pdf".*?</document>', "", bundle.payload, flags=re.S,
    )
    for e in PLANTED:
        assert e.claim_id not in filler
    r = random.Random(1)
    assert not {int(_money(r, 300, 3000)) for _ in range(20_000)} & {e.amount for e in PLANTED}


def test_same_seed_same_archive(tmp_path: Path, scaled) -> None:
    _, bundle = scaled
    generate_haystack(tmp_path, 80_000, seed=7)
    assert build_hawk_bundle(tmp_path).stats.prefix_sha256 == bundle.stats.prefix_sha256


def test_demo_scale_cli(tmp_path: Path) -> None:
    out = tmp_path / "b.hawk"
    r = runner.invoke(cli.app, ["demo", "--scale", "60k", "--out-dir", str(tmp_path / "a"), "--bundle-out", str(out)])
    assert r.exit_code == 0, r.output
    assert "filler PDFs" in r.output and HawkBundle.load(out).stats.documents > 4
    r = runner.invoke(cli.app, ["demo", "--scale", "3.6M", "--out-dir", str(tmp_path / "c")])
    assert r.exit_code == 1 and "over the" in r.output
