from pathlib import Path

import pytest
from pypdf import PdfReader

from claimhawk.demo_generator import _write_pdf, generate_synthetic_archive

EVIDENCE = {
    "SPD_2026_Family_Gold.pdf": {
        12: ["Out-of-Pocket Maximum: $6,500", "Plan Coinsurance becomes 0%"],
        48: ["CPT 92551", "Denial under CO-50", "is prohibited when a documented pediatric referral"],
        73: ["Revenue Code 0450", "must be disallowed"],
        91: ["may NOT balance-bill", "Out-of-Pocket Maximum."],
    },
    "EOB_Ledger_2026.pdf": {
        2: ["CO-50", "Member Responsibility Billed: $680.00"],
        3: ["Balance Billed to Member: $370.00"],
        4: ["Cumulative Family OOP Reached: $6,500.00"],
        5: ["Member Coinsurance Charged (20%): $540.00", "met on 2026-07-19"],
    },
    "Itemized_Bill_2026_0891.pdf": {1: ["Main ED Transfer", "Total Statement Balance: $2,980.00"]},
    "AVS_2026_03_18_Pediatrics.pdf": {1: ["CPT 92567 (Tympanometry) prior to speech therapy evaluation"]},
}


@pytest.fixture(scope="module")
def archive(tmp_path_factory) -> Path:
    return generate_synthetic_archive(tmp_path_factory.mktemp("demo"))


def _page_text(path: Path, page: int) -> str:
    text = PdfReader(str(path)).pages[page - 1].extract_text() or ""
    return " ".join(text.split())


def test_planted_evidence_survives_pdf_text_extraction(archive: Path) -> None:
    for name, pages in EVIDENCE.items():
        for page, needles in pages.items():
            text = _page_text(archive / name, page)
            for needle in needles:
                assert needle in text, f"{name} p{page} lost: {needle}"


def test_pdf_page_numbers_match_headers(archive: Path) -> None:
    for pdf in archive.glob("*.pdf"):
        reader = PdfReader(str(pdf))
        total = len(reader.pages)
        for idx, page in enumerate(reader.pages, start=1):
            assert f"Page {idx} of {total}" in (page.extract_text() or "")


def test_spd_has_95_pages(archive: Path) -> None:
    assert len(PdfReader(str(archive / "SPD_2026_Family_Gold.pdf")).pages) == 95


def test_overflowing_page_is_rejected(tmp_path: Path) -> None:
    body = "\n".join(f"line {i}" for i in range(200))
    with pytest.raises(ValueError, match="overflows"):
        _write_pdf(tmp_path / "x.pdf", [body])
