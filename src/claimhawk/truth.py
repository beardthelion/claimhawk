"""Ground truth for the synthetic demo archive, and honest scoring against it."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from claimhawk.rag_baseline import ChunkedRagBaseline


@dataclass(frozen=True)
class PlantedError:
    key: str
    claim_id: str
    amount: int
    anchors: tuple[tuple[str, int], ...]
    question: str
    needles: tuple[str, ...]
    markers: tuple[str, ...] = ()


SPD = "SPD_2026_Family_Gold.pdf"
EOB = "EOB_Ledger_2026.pdf"
BILL = "Itemized_Bill_2026_0891.pdf"
AVS = "AVS_2026_03_18_Pediatrics.pdf"

PLANTED: tuple[PlantedError, ...] = (
    PlantedError(
        key="pediatric_denial",
        claim_id="EOB-2026-0412",
        amount=680,
        anchors=((EOB, 2), (SPD, 48), (AVS, 1)),
        question="Why was pediatric audiometry CPT 92551 and tympanometry 92567 denied CO-50 after a speech delay referral?",
        needles=("EOB-2026-0412", "SECTION 6.4: PEDIATRIC", "expressive speech delay"),
        markers=("92551", "92567"),
    ),
    PlantedError(
        key="duplicate_facility_fee",
        claim_id="BILL-2026-0891",
        amount=1250,
        anchors=((BILL, 1), (SPD, 73)),
        question="Was revenue code 0450 emergency facility fee billed twice for an urgent care to emergency department transfer?",
        needles=("BILL-2026-0891", "SECTION 9.2: SINGLE-EPISODE"),
        markers=("0450",),
    ),
    PlantedError(
        key="oop_max_overcollection",
        claim_id="EOB-2026-0915",
        amount=540,
        anchors=((EOB, 5), (EOB, 4), (SPD, 12)),
        question="Did the insurer keep charging 20% coinsurance after the family out-of-pocket maximum was reached?",
        needles=("EOB-2026-0915", "EOB-2026-0719", "SECTION 2: DEDUCTIBLES"),
        markers=("coinsurance",),
    ),
    PlantedError(
        key="balance_billing",
        claim_id="EOB-2026-0622",
        amount=370,
        anchors=((EOB, 3), (SPD, 91)),
        question="Did an out-of-network anesthesia assistant balance bill the member at an in-network surgery center?",
        needles=("EOB-2026-0622", "SECTION 11.8: NO SURPRISES"),
        markers=("anesthesia",),
    ),
)
TOTAL = sum(e.amount for e in PLANTED)

_CITE = re.compile(
    r"([A-Za-z0-9_.\-]+\.pdf)\W{0,3}(?:pages?|pp?\.?)?\s*(\d+)(?:\s*[-\u2013]\s*(\d+))?", re.IGNORECASE
)
_DOC = re.compile(r'<document name="([^"]+)" total_pages="(\d+)"')
MAX_RANGE = 3


def _amount_re(amount: int) -> re.Pattern[str]:
    digits = f"{amount:,}".replace(",", ",?")
    return re.compile(rf"(?<![\d,.])\$?{digits}(?:\.00)?(?![\d,])")


def cited_pages(answer: str) -> set[tuple[str, int]]:
    """Every (file, page) the answer cites. A range counts only when it is at most 3 pages wide."""
    pages: set[tuple[str, int]] = set()
    for name, first, last in _CITE.findall(answer):
        lo = int(first)
        hi = int(last) if last else lo
        if hi < lo or hi - lo + 1 > MAX_RANGE:
            hi = lo
        pages.update((name, p) for p in range(lo, hi + 1))
    return pages


def bundle_pages(payload: str) -> dict[str, int]:
    return {name: int(total) for name, total in _DOC.findall(payload)}


def score_answer(answer: str, payload: str) -> dict:
    """Score a free-text audit answer against the four planted errors."""
    known = bundle_pages(payload)
    cites = cited_pages(answer)
    bad = sorted(f"{n}:p{p}" for n, p in cites if n not in known or not 1 <= p <= known[n])
    errors = {}
    for e in PLANTED:
        amount = _amount_re(e.amount)
        # A finding counts when its exact dollar amount sits near the claim id or a code that only
        # this error involves. Answers often name the CPT code and cite the page without the claim id.
        names = "|".join(re.escape(n) for n in (e.claim_id, *e.markers))
        found = any(
            amount.search(answer[max(0, m.start() - 500) : m.end() + 500])
            for m in re.finditer(names, answer, re.IGNORECASE)
        )
        right = [f"{n}:p{p}" for n, p in e.anchors if (n, p) in cites]
        errors[e.key] = {
            "found": found,
            "citations_right": len(right),
            "citations_required": len(e.anchors),
            "missing": [f"{n}:p{p}" for n, p in e.anchors if (n, p) not in cites],
        }
    return {
        "found": sum(v["found"] for v in errors.values()),
        "planted": len(PLANTED),
        "total_stated": bool(_amount_re(TOTAL).search(answer)),
        "bad_citations": bad,
        "errors": errors,
    }


def rag_recall(rag: ChunkedRagBaseline, generic_question: str, k: int = 4) -> dict:
    """Which evidence strings land in the top-k chunks, for the dashboard question and per-error questions."""

    def hits(question: str, needles: Iterable[str]) -> list[bool]:
        text = "\n".join(chunk for _, _, chunk in rag.search_chunks(question, k=k))
        return [n in text for n in needles]

    generic = {e.key: hits(generic_question, e.needles) for e in PLANTED}
    targeted = {e.key: hits(e.question, e.needles) for e in PLANTED}
    return {
        "k": k,
        "generic": generic,
        "targeted": targeted,
        "generic_evidence": f"{sum(sum(v) for v in generic.values())}/{sum(len(e.needles) for e in PLANTED)}",
        "targeted_evidence": f"{sum(sum(v) for v in targeted.values())}/{sum(len(e.needles) for e in PLANTED)}",
        "targeted_complete": sum(all(v) for v in targeted.values()),
        "generic_complete": sum(all(v) for v in generic.values()),
    }
