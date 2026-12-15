"""Seeded filler around the four planted errors, so the demo can run at multi-million-token scale.

The four demo documents are written unchanged, so every ground-truth anchor in truth.py still
holds. Around them go years of ordinary paperwork for the same household: earlier plan years'
SPDs, formularies, a provider directory, EOB ledgers, itemized statements and visit notes.
The filler borrows the planted errors' vocabulary (CO-50, revenue code 0450, coinsurance,
out-of-network anesthesia) in claims that are correct, so keyword retrieval has look-alikes
to rank and the real evidence pairs sit far apart in the bundle.

Filler never reuses a 2026 claim or bill id and never draws a planted dollar amount as a charge.
Derived figures (allowed, plan paid, totals) can still land on one by chance.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from reportlab.lib.pagesizes import letter

from claimhawk.demo_generator import LINE_HEIGHT, MARGIN, _layout_page, _write_pdf, generate_synthetic_archive
from claimhawk.packer import estimate_tokens

DEFAULT_SEED = 2026
CORE_TOKENS = 11_000  # the four demo documents, packed
YEARS = tuple(range(2019, 2026))
_PLANTED_DOLLARS = {370, 540, 680, 1250, 2840}

_WIDTH, _HEIGHT = letter
_MAX_WIDTH = _WIDTH - 2 * MARGIN
_PAGE_LINES = int((_HEIGHT - 2 * MARGIN - 24) // LINE_HEIGHT)

ADULT_A, ADULT_B = "Adult A", "Adult B"
BIRTHS = {"Child A": date(2021, 11, 9), "Child B": date(2024, 1, 22)}

CLINICIANS = (
    "Dr. Priya Raman, MD", "Dr. Marcus Feld, DO", "Dr. Hannah Osei, MD", "Dr. Tomas Lindqvist, MD",
    "Dr. Grace Whitfield, MD", "Dr. Omar Haddad, MD", "Kim Duarte, NP", "Dr. Ruth Calloway, MD",
)
PROVIDERS = (
    ("Valley Pediatric Clinic", True), ("Lakeside Family Medicine", True), ("Metro Children's Hospital", True),
    ("Oakridge Specialty Clinic", True), ("Regional Outpatient Surgery Center", True),
    ("Northgate Imaging", True), ("Harbor Physical Therapy", True), ("Summit Dermatology", False),
    ("Crescent Orthopedics", True), ("Brightpath Behavioral Health", True), ("Cedar Urgent Care", True),
    ("Westfield Anesthesia Partners", False), ("Pinecrest Laboratory Services", True),
)
SERVICES = (
    ("99213", "Office Visit, Est. Patient, Low"), ("99214", "Office Visit, Est. Patient, Moderate"),
    ("99392", "Preventive Visit, Age 1-4"), ("99395", "Preventive Visit, Age 18-39"),
    ("85025", "Complete Blood Count"), ("80053", "Comprehensive Metabolic Panel"),
    ("87880", "Rapid Strep Test"), ("71046", "Chest X-Ray, 2 Views"), ("73610", "Ankle X-Ray, 3 Views"),
    ("97110", "Therapeutic Exercise, 15 min"), ("90686", "Influenza Vaccine"), ("90707", "MMR Vaccine"),
    ("92551", "Pure Tone Audiometry Screening"), ("92567", "Tympanometry"), ("99284", "ED Visit, Moderate"),
    ("00790", "Anesthesia, Upper Abdominal"), ("17110", "Destruction of Benign Lesions"),
    ("90837", "Psychotherapy, 60 min"), ("76805", "Obstetric Ultrasound"), ("15823", "Blepharoplasty"),
)
DRUGS = (
    "amoxicillin 400mg/5mL susp", "azithromycin 250mg tab", "cetirizine 10mg tab", "fluticasone 50mcg spray",
    "albuterol 90mcg inhaler", "montelukast 4mg chew", "ibuprofen 100mg/5mL susp", "lisinopril 10mg tab",
    "atorvastatin 20mg tab", "metformin 500mg tab", "levothyroxine 50mcg tab", "sertraline 50mg tab",
    "omeprazole 20mg cap", "prenatal vitamin tab", "ondansetron 4mg ODT", "prednisolone 15mg/5mL soln",
    "mupirocin 2% oint", "hydrocortisone 2.5% cream", "amlodipine 5mg tab", "escitalopram 10mg tab",
    "insulin glargine 100u/mL pen", "adalimumab 40mg/0.4mL pen", "epinephrine 0.3mg auto-injector",
)
CITIES = ("Fairview", "Riverton", "Oak Hollow", "Millbrook", "Cedar Falls", "Brookside", "Kingsport Heights")
STREETS = ("Maple Ave", "Commerce Blvd", "Hospital Dr", "Elm St", "Parkway Plaza", "Ridge Rd", "Station St")
SPECIALTIES = (
    "Pediatrics", "Family Medicine", "Audiology", "Anesthesiology", "Radiology", "Orthopedics",
    "Dermatology", "Behavioral Health", "Obstetrics", "Physical Therapy", "Emergency Medicine", "Pathology",
)

_SPD_TOPICS = (
    ("ELIGIBILITY & ENROLLMENT", [
        "Dependents remain eligible through the end of the month in which they turn 26.",
        "A newborn is covered from birth if enrolled within 31 days of the date of birth.",
        "Qualifying life events open a 30-day special enrollment window.",
    ]),
    ("COORDINATION OF BENEFITS", [
        "When both parents carry coverage, the plan of the parent whose birthday falls first in the year is primary.",
        "This Plan does not pay more than its normal benefit when another plan is primary.",
    ]),
    ("PRIOR AUTHORIZATION", [
        "Advanced imaging (MRI, CT, PET) requires prior authorization except in an emergency.",
        "Inpatient admissions must be reported within 48 hours of an emergency admission.",
        "Failure to obtain prior authorization reduces the benefit by 50%, up to $500 per occurrence.",
    ]),
    ("HEARING SERVICES", [
        "Hearing screening for adults is covered once every 36 months when billed with a preventive visit.",
        "Diagnostic audiology for adults is subject to deductible and coinsurance.",
        "Hearing aids are excluded except as required by state mandate.",
    ]),
    ("EMERGENCY & URGENT CARE", [
        "Emergency room visits are covered at the in-network level regardless of the facility's network status.",
        "Urgent care visits carry a flat copay and do not require a referral.",
        "Revenue code 0450 facility charges are paid under the emergency benefit when the visit meets prudent layperson criteria.",
    ]),
    ("COST SHARING", [
        "Coinsurance applies after the deductible is met and until the out-of-pocket maximum is reached.",
        "Copays for office visits count toward the out-of-pocket maximum but not the deductible.",
        "Amounts above the allowed amount for out-of-network providers do not count toward the out-of-pocket maximum.",
    ]),
    ("OUT-OF-NETWORK SERVICES", [
        "Out-of-network providers may bill the member for charges above the allowed amount unless federal law prohibits it.",
        "Members who sign a notice-and-consent form before a scheduled service may be billed at out-of-network rates.",
    ]),
    ("PHARMACY BENEFIT", [
        "Tier 1 generics carry a $10 copay; Tier 2 preferred brands a $40 copay; Tier 3 a $75 copay.",
        "Specialty drugs are limited to a 30-day supply through the designated specialty pharmacy.",
        "Step therapy applies to selected drug classes listed in the formulary.",
    ]),
    ("MENTAL HEALTH PARITY", [
        "Behavioral health office visits are covered at the same cost share as primary care visits.",
        "Residential treatment requires prior authorization and concurrent review.",
    ]),
    ("EXCLUSIONS", [
        "Cosmetic procedures, including blepharoplasty without documented visual field loss, are excluded.",
        "Services that are not medically necessary are excluded; the member may request the clinical criteria used.",
        "Experimental or investigational treatment is excluded except approved clinical trial routine costs.",
    ]),
    ("CLAIMS & APPEALS", [
        "Claims must be filed within 180 days of the date of service.",
        "An internal appeal must be filed within 180 days of an adverse benefit determination.",
        "External review is available within 4 months of a final internal adverse determination.",
    ]),
    ("PRIVACY & COBRA", [
        "Protected health information is used only for treatment, payment and health care operations.",
        "COBRA continuation is available for up to 18 months after a qualifying event.",
    ]),
)


def parse_scale(value: str) -> int:
    """'3.3M', '500k' or '3300000' to a token count."""
    text = value.strip().lower().replace(",", "").replace("_", "")
    mult = 1
    if text.endswith("m"):
        mult, text = 1_000_000, text[:-1]
    elif text.endswith("k"):
        mult, text = 1_000, text[:-1]
    try:
        tokens = int(float(text) * mult)
    except ValueError:
        raise ValueError(f"--scale takes a token count such as 3.3M or 500k, got {value!r}") from None
    if tokens <= 0:
        raise ValueError(f"--scale must be positive, got {value!r}")
    return tokens


def _money(r: random.Random, lo: int, hi: int) -> float:
    while True:
        dollars = r.randint(lo, hi)
        if dollars not in _PLANTED_DOLLARS:
            return dollars + r.choice((0, 0, 0, 25, 50, 75, r.randint(1, 99))) / 100


def _fmt(amount: float) -> str:
    return "$" + f"{amount:,.2f}"


def _day(r: random.Random, year: int) -> date:
    return date(year, 1, 1) + timedelta(days=r.randrange(365))


def _members(on: date) -> list[str]:
    return [ADULT_A, ADULT_B] + [m for m, born in BIRTHS.items() if born <= on]


def _age(member: str, on: date) -> str:
    born = BIRTHS.get(member)
    if born is None:
        return member
    years = on.year - born.year - ((on.month, on.day) < (born.month, born.day))
    return f"{member} (Age {years})" if years else f"{member} (Age {(on - born).days // 30} mo)"


@dataclass
class _Doc:
    name: str
    header: str
    block: Callable[[random.Random, int], str]
    pages: list[str] = field(default_factory=list)
    count: int = 0  # blocks written, for running ids
    held: str | None = None  # a block that did not fit the last page opens the next one

    def page(self, r: random.Random) -> str:
        blocks, used = [self.header], len(_layout_page(self.header, _MAX_WIDTH))
        while True:
            block = self.held if self.held is not None else self.block(r, self.count)
            self.held = None
            lines = len(_layout_page(block, _MAX_WIDTH)) + 1
            if used + lines > _PAGE_LINES:
                if len(blocks) == 1:
                    raise ValueError(f"{self.name}: one block does not fit a page")
                self.held = block
                return "\n\n".join(blocks)
            blocks.append(block)
            used += lines
            self.count += 1


class _Ledger:
    """One plan year's claims, so cumulative out-of-pocket figures add up and stop at the maximum."""

    def __init__(self, year: int, oop_max: float, prefix: str = "EOB", separate: str = "") -> None:
        self.year, self.oop_max, self.prefix, self.separate = year, oop_max, prefix, separate
        self.oop = 0.0

    def claim(self, r: random.Random, n: int) -> str:
        on = date(self.year, 1, 1) + timedelta(days=min(364, n // 4))
        member = r.choice(_members(on))
        prov, in_net = r.choice(PROVIDERS)
        code, desc = r.choice(SERVICES)
        billed = _money(r, 60, 4200)
        allowed = round(billed * r.uniform(0.45, 0.85), 2)
        cid = f"{self.prefix}-{self.year}-{n + 1001:04d}"
        head = (
            f"CLAIM ID: {cid} | Date of Service: {on.isoformat()} | Patient: {_age(member, on)} | "
            f"Provider: {prov} ({'In-Network' if in_net else 'Out-of-Network'})"
        )
        roll = r.random()
        if roll < 0.06:
            line = (f"Line 1: CPT {code} ({desc}) - Billed: {_fmt(billed)} | Allowed: $0.00 | Plan Paid: $0.00 | "
                    f"Member Responsibility: $0.00 | Denial Code: CO-50 (provider liability, no clinical documentation submitted)")
        elif roll < 0.10:
            line = (f"Line 1: CPT {code} ({desc}) - Billed: {_fmt(billed)} | Allowed: $0.00 | Plan Paid: $0.00 | "
                    f"Member Responsibility: $0.00 | Denial Code: CO-97 (bundled into the primary procedure)")
        else:
            share = 0.0 if self.oop >= self.oop_max else min(round(allowed * 0.2, 2), round(self.oop_max - self.oop, 2))
            self.oop = round(self.oop + share, 2)
            note = "PR-2 Coinsurance 20%" if share else "Out-of-Pocket Maximum met: plan pays 100%"
            line = (f"Line 1: CPT {code} ({desc}) - Billed: {_fmt(billed)} | Allowed: {_fmt(allowed)} | "
                    f"Plan Paid: {_fmt(allowed - share)} | Member Responsibility: {_fmt(share)} ({note})")
            if not in_net:
                line += " | Provider agreed to accept the allowed amount; no balance bill"
        tail = (f"Separate {self.separate} benefit; does not accumulate to the medical out-of-pocket maximum."
                if self.separate else f"Cumulative Family OOP: {_fmt(self.oop)} of {_fmt(self.oop_max)}")
        return f"{head}\n{line}\n{tail}"


def _spd_block(year: int, oop_max: float) -> Callable[[random.Random, int], str]:
    def block(r: random.Random, n: int) -> str:
        title, sentences = _SPD_TOPICS[n % len(_SPD_TOPICS)]
        body = " ".join(r.sample(sentences, len(sentences)))
        return (f"SECTION {n // 6 + 1}.{n % 6 + 1}: {title} (PLAN YEAR {year})\n{body} "
                f"For plan year {year} the Family In-Network Out-of-Pocket Maximum is {_fmt(oop_max)}.")
    return block


def _formulary_block(year: int) -> Callable[[random.Random, int], str]:
    def block(r: random.Random, n: int) -> str:
        rows = []
        for drug in r.sample(DRUGS, 4):
            tier = r.choice((1, 1, 2, 2, 3, 4))
            flags = "/".join(f for f in ("PA" if tier >= 3 else "", "QL" if r.random() < 0.3 else "",
                                         "ST" if r.random() < 0.15 else "") if f) or "none"
            rows.append(f"{drug} | Tier {tier} | Restrictions: {flags} | {year} retail copay "
                        f"{('$10', '$40', '$75', '25% up to $250')[tier - 1]}")
        return "\n".join(rows)
    return block


def _directory_block(r: random.Random, n: int) -> str:
    return (f"{r.choice(CLINICIANS)} | {r.choice(SPECIALTIES)} | {r.randint(100, 9899)} {r.choice(STREETS)}, "
            f"{r.choice(CITIES)} | Phone 555-01{r.randint(0, 99):02d} | NPI 9{r.randint(0, 999_999_999):09d} | "
            f"{'Accepting new patients' if r.random() < 0.7 else 'Not accepting new patients'} | In-Network")


def _bill_block(year: int) -> Callable[[random.Random, int], str]:
    def block(r: random.Random, n: int) -> str:
        on = _day(r, year)
        er = r.random() < 0.3
        lines = [("0450", "Emergency Room Facility Fee", _money(r, 600, 2400))] if er else []
        pool = (("0300", "Laboratory"), ("0320", "Diagnostic Radiology"), ("0250", "Pharmacy"),
                ("0270", "Medical/Surgical Supplies"), ("0420", "Physical Therapy"), ("0636", "Drugs, Detailed Coding"))
        for code, desc in r.sample(pool, r.randint(2, 4)):
            lines.append((code, desc, _money(r, 20, 900)))
        total = sum(a for _, _, a in lines)
        rows = [f"Line {i:02d} | Rev Code {c} | {d} | {_fmt(a)}" for i, (c, d, a) in enumerate(lines, start=1)]
        member = r.choice(_members(on))
        return (f"ITEMIZED STATEMENT - BILL-{year}-{n + 2001:04d} | Date of Service: {on.isoformat()} | "
                f"Patient: {_age(member, on)} | Facility: {r.choice(PROVIDERS)[0]}\n" + "\n".join(rows) +
                f"\nStatement Total: {_fmt(total)} | Insurance Adjustments Applied | "
                f"{'Single emergency facility fee for this episode' if er else 'No facility fee'}")
    return block


_COMPLAINTS = ("cough for 5 days", "ear pain", "ankle sprain", "rash on forearm", "fever since yesterday",
               "follow-up for blood pressure", "annual wellness exam", "low back pain", "sore throat",
               "anxiety follow-up", "medication refill", "wheezing at night")
_PLANS = ("Supportive care and return precautions reviewed.", "Labs ordered; results to portal.",
          "Prescription sent to pharmacy.", "Follow up in 4 weeks.", "Referred to physical therapy.",
          "Vaccines administered per schedule.", "Imaging ordered.", "Continue current medication.")


def _note_block(year: int) -> Callable[[random.Random, int], str]:
    def block(r: random.Random, n: int) -> str:
        on = _day(r, year)
        member = r.choice(_members(on))
        return (f"VISIT NOTE - Date: {on.isoformat()} | Patient: {_age(member, on)} | Clinician: {r.choice(CLINICIANS)}\n"
                f"Chief complaint: {r.choice(_COMPLAINTS)}. Vitals: T {r.uniform(97.6, 101.2):.1f} F, "
                f"HR {r.randint(62, 128)}, BP {r.randint(98, 138)}/{r.randint(58, 88)}.\n"
                f"Assessment: {r.choice(_COMPLAINTS).capitalize()}, stable. Plan: {r.choice(_PLANS)} {r.choice(_PLANS)}")
    return block


def _filler_docs() -> dict[str, list[_Doc]]:
    oop = {y: 5000.0 + 250 * (y - 2019) for y in YEARS}
    plan = [_Doc(f"SPD_{y}_Family_Gold.pdf", f"SUMMARY PLAN DESCRIPTION - FAMILY GOLD - PLAN YEAR {y}", _spd_block(y, oop[y]))
            for y in YEARS[-5:]]
    plan += [_Doc(f"Formulary_{y}.pdf", f"PRESCRIPTION DRUG FORMULARY - PLAN YEAR {y}", _formulary_block(y)) for y in YEARS]
    plan.append(_Doc("Plan_Provider_Directory_2026.pdf", "IN-NETWORK PROVIDER DIRECTORY - 2026", _directory_block))
    eobs = [_Doc(f"EOB_Ledger_{y}.pdf", f"EXPLANATION OF BENEFITS LEDGER - PLAN YEAR {y}", _Ledger(y, oop[y]).claim)
            for y in YEARS]
    eobs.append(_Doc("EOB_Dental_2026.pdf", "DENTAL EXPLANATION OF BENEFITS - 2026",
                     _Ledger(2026, 1500.0, "DEN", "dental").claim))
    eobs.append(_Doc("EOB_Vision_2026.pdf", "VISION EXPLANATION OF BENEFITS - 2026",
                     _Ledger(2026, 400.0, "VIS", "vision").claim))
    bills = [_Doc(f"Itemized_Bills_{y}.pdf", f"PROVIDER STATEMENTS - {y}", _bill_block(y)) for y in YEARS]
    notes = [_Doc(f"Visit_Notes_{y}.pdf", f"CLINICAL VISIT NOTES - {y}", _note_block(y)) for y in YEARS]
    return {"plan": plan, "eobs": eobs, "bills": bills, "notes": notes}


_SHARE = {"plan": 0.2, "eobs": 0.4, "bills": 0.2, "notes": 0.2}


def _page_overhead(name: str, n: int) -> int:
    """Tokens the packer adds around a page body: the page tag, the anchor and the PDF's header line."""
    return estimate_tokens(f'<page number="{n}" anchor="[{name}:p{n}]">\n{name} - Page {n} of {n}\n</page>\n')


def generate_haystack(target_dir: Path, target_tokens: int, seed: int = DEFAULT_SEED) -> dict:
    """Write the demo archive plus seeded filler sized to about target_tokens (o200k_base).

    Same seed and target, same text. Returns per-file page counts and the size estimate.
    """
    if target_tokens < CORE_TOKENS * 2:
        raise ValueError(f"--scale must be at least {CORE_TOKENS * 2:,} tokens")
    generate_synthetic_archive(target_dir)
    budget = target_tokens - CORE_TOKENS
    pages: dict[str, int] = {}
    estimate = CORE_TOKENS
    for group, docs in _filler_docs().items():
        rngs = [random.Random(f"{seed}:{d.name}") for d in docs]
        goal, used, i = budget * _SHARE[group], 0, 0
        while used < goal:
            doc, r = docs[i % len(docs)], rngs[i % len(docs)]
            body = doc.page(r)
            doc.pages.append(body)
            used += estimate_tokens(body) + _page_overhead(doc.name, len(doc.pages))
            i += 1
        for doc in docs:
            if doc.pages:
                _write_pdf(target_dir / doc.name, doc.pages)
                pages[doc.name] = len(doc.pages)
        estimate += used
    return {"seed": seed, "target_tokens": target_tokens, "estimated_tokens": estimate,
            "filler_pages": sum(pages.values()), "files": pages}
