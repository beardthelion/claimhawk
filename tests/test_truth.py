from pathlib import Path

import pytest

from claimhawk.demo_generator import generate_synthetic_archive
from claimhawk.packer import build_hawk_bundle
from claimhawk.prompts import DASHBOARD_QUESTION
from claimhawk.rag_baseline import ChunkedRagBaseline
from claimhawk.truth import PLANTED, TOTAL, bundle_pages, cited_pages, rag_recall, score_answer


@pytest.fixture(scope="module")
def payload(tmp_path_factory) -> str:
    return build_hawk_bundle(generate_synthetic_archive(tmp_path_factory.mktemp("d"))).payload


PERFECT = """
1. EOB-2026-0412 denied CPT 92551 and 92567 under CO-50: $680.00 recoverable.
   [EOB_Ledger_2026.pdf:p2] [SPD_2026_Family_Gold.pdf:p48] [AVS_2026_03_18_Pediatrics.pdf:p1]
2. BILL-2026-0891 bills rev code 0450 twice: $1,250 recoverable.
   [Itemized_Bill_2026_0891.pdf:p1] [SPD_2026_Family_Gold.pdf:p73]
3. EOB-2026-0915 charged $540.00 coinsurance after the maximum was met.
   [EOB_Ledger_2026.pdf:p5] [EOB_Ledger_2026.pdf:p4] [SPD_2026_Family_Gold.pdf:p12]
4. EOB-2026-0622 balance billed $370.
   [EOB_Ledger_2026.pdf:p3] [SPD_2026_Family_Gold.pdf:p91]
Total recoverable: $2,840.
"""


def test_planted_amounts_sum_to_2840() -> None:
    assert TOTAL == 2840 == 680 + 1250 + 540 + 370


def test_planted_anchors_exist_in_the_generated_bundle(payload: str) -> None:
    pages = bundle_pages(payload)
    for e in PLANTED:
        for name, page in e.anchors:
            assert 1 <= page <= pages[name]


def test_perfect_answer_scores_everything(payload: str) -> None:
    s = score_answer(PERFECT, payload)
    assert s["found"] == 4 and s["total_stated"] and s["bad_citations"] == []
    assert all(v["citations_right"] == v["citations_required"] for v in s["errors"].values())


def test_wrong_amount_is_not_found(payload: str) -> None:
    s = score_answer(PERFECT.replace("$1,250", "$2,500"), payload)
    assert s["errors"]["duplicate_facility_fee"]["found"] is False
    assert s["found"] == 3


def test_amount_must_match_exactly_not_as_a_prefix(payload: str) -> None:
    s = score_answer("EOB-2026-0622 balance billed $3,700", payload)
    assert s["errors"]["balance_billing"]["found"] is False


def test_bare_amounts_without_any_identifier_are_not_found(payload: str) -> None:
    assert score_answer("$680 and $1,250 and $540 and $370", payload)["found"] == 0


def test_finding_without_claim_id_counts_via_its_own_code(payload: str) -> None:
    answer = "Wrongful CO-50 denial of CPT 92551 / 92567. Recoverable: $680.00 [EOB_Ledger_2026.pdf:p2]"
    s = score_answer(answer, payload)
    assert s["errors"]["pediatric_denial"]["found"] is True and s["found"] == 1


def test_amount_far_from_the_identifier_does_not_count(payload: str) -> None:
    answer = "CPT 92551 was denied. " + "filler " * 200 + "The unrelated total is $680."
    assert score_answer(answer, payload)["errors"]["pediatric_denial"]["found"] is False


def test_hallucinated_citations_are_flagged(payload: str) -> None:
    s = score_answer("EOB-2026-0412 $680 [SPD_2026_Family_Gold.pdf:p400] [Nope.pdf:p1]", payload)
    assert sorted(s["bad_citations"]) == ["Nope.pdf:p1", "SPD_2026_Family_Gold.pdf:p400"]


def test_missing_citations_are_listed(payload: str) -> None:
    s = score_answer("EOB-2026-0622 balance billed $370 [EOB_Ledger_2026.pdf:p3]", payload)
    e = s["errors"]["balance_billing"]
    assert e["citations_right"] == 1 and e["missing"] == ["SPD_2026_Family_Gold.pdf:p91"]


def test_citation_formats_and_ranges() -> None:
    got = cited_pages("SPD_2026_Family_Gold.pdf, page 48; EOB_Ledger_2026.pdf:p2-3; X.pdf:p1-40")
    assert ("SPD_2026_Family_Gold.pdf", 48) in got
    assert {("EOB_Ledger_2026.pdf", 2), ("EOB_Ledger_2026.pdf", 3)} <= got
    assert ("X.pdf", 1) in got and ("X.pdf", 2) not in got


def test_rag_recall_counts_evidence(payload: str) -> None:
    r = rag_recall(ChunkedRagBaseline(payload), DASHBOARD_QUESTION, k=4)
    assert r["k"] == 4 and set(r["targeted"]) == {e.key for e in PLANTED}
    assert 0 <= r["targeted_complete"] <= 4
    assert r["targeted_evidence"].endswith("/10")
    none = rag_recall(ChunkedRagBaseline(payload), DASHBOARD_QUESTION, k=0)
    assert none["targeted_evidence"] == "0/10"


def test_rag_baseline_basics() -> None:
    rag = ChunkedRagBaseline("alpha beta\n" * 400 + "needle-token unique\n", chunk_chars=512)
    assert rag.search_chunks("zzzz", k=3) == []
    top = rag.search_chunks("needle-token", k=1)
    assert "needle-token" in top[0][2]
    assert rag.search("needle-token", k=1)[0].count("needle-token") == 1
