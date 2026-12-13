from __future__ import annotations

from pathlib import Path
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas


BODY_FONT = ("Helvetica", 9.5)
LINE_HEIGHT = 13
MARGIN = 54


def _layout_page(body: str, max_width: float) -> list[str]:
    """Wrap a page body to the printable width. Long lines wrap; none are cut."""
    lines: list[str] = []
    for raw in body.splitlines():
        lines.extend(simpleSplit(raw, BODY_FONT[0], BODY_FONT[1], max_width) or [""])
    return lines


def _write_pdf(path: Path, pages: list[str]) -> None:
    """Write one PDF page per entry so anchor pN always matches the page header.

    Raises ValueError if a body does not fit on a single page, since a spill
    would shift every later page number away from its anchor.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=letter)
    width, height = letter
    max_width = width - 2 * MARGIN
    for page_num, body in enumerate(pages, start=1):
        lines = _layout_page(body, max_width)
        y = height - MARGIN
        c.setFont("Helvetica-Bold", 11)
        c.drawString(MARGIN, y, f"{path.name} - Page {page_num} of {len(pages)}")
        y -= 24
        c.setFont(*BODY_FONT)
        for line in lines:
            if y < MARGIN:
                raise ValueError(f"{path.name} page {page_num} overflows one PDF page")
            c.drawString(MARGIN, y, line)
            y -= LINE_HEIGHT
        c.showPage()
    c.save()


def generate_synthetic_archive(target_dir: Path) -> Path:
    """Creates a realistic multi-PDF household insurance & EOB archive with 4 planted errors ($2,840)."""
    target_dir.mkdir(parents=True, exist_ok=True)

    # 1. Multi-page Summary Plan Description (SPD) with buried policy riders on specific pages
    spd_pages: list[str] = []
    for p in range(1, 96):
        if p == 12:
            spd_pages.append(
                "SECTION 2: DEDUCTIBLES & OUT-OF-POCKET MAXIMUMS (PLAN YEAR 2026)\n"
                "Individual In-Network Deductible: $2,000\n"
                "Family In-Network Deductible: $4,000\n"
                "Family In-Network Out-of-Pocket Maximum: $6,500\n"
                "MANDATE: Once cumulative Family In-Network Out-of-Pocket spending reaches $6,500.00 within "
                "the calendar year, Plan Coinsurance becomes 0% (100% Plan Paid) for all covered in-network services."
            )
        elif p == 48:
            spd_pages.append(
                "SECTION 6.4: PEDIATRIC SENSORY & DEVELOPMENTAL SCREENING RIDER\n"
                "Covered Preventive & Diagnostic Pediatric Services (Ages 0-18):\n"
                "CPT 92551 (Pure Tone Audiometry Screening) and CPT 92567 (Tympanometry) are covered at 100% "
                "with $0 member cost-sharing when ordered by an in-network pediatrician following a developmental "
                "or speech-delay screening note. Denial under CO-50 (Medical Necessity) is prohibited when a "
                "documented pediatric referral order accompanies the date of service."
            )
        elif p == 73:
            spd_pages.append(
                "SECTION 9.2: SINGLE-EPISODE FACILITY FEE BUNDLING RULE\n"
                "When a member is evaluated at an affiliated hospital-owned Urgent Care clinic and transferred "
                "on the same calendar date to the main Emergency Department within the same hospital system, "
                "only ONE Emergency/Urgent Facility Fee (Revenue Code 0450) may be billed per episode of care. "
                "Duplicate Revenue Code 0450 facility charges on the same date of service must be disallowed."
            )
        elif p == 91:
            spd_pages.append(
                "SECTION 11.8: NO SURPRISES & ANCILLARY IN-NETWORK RATE PROTECTION\n"
                "For any scheduled outpatient surgical or diagnostic procedure performed at an In-Network facility, "
                "ancillary providers (anesthesiology, pathology, radiology, assistant surgeons) may NOT balance-bill "
                "the member above the Plan's In-Network Allowed Amount. Member liability is strictly limited to "
                "applicable in-network coinsurance up to the Out-of-Pocket Maximum."
            )
        else:
            spd_pages.append(
                f"SECTION {p // 8 + 1}.{p % 8 + 1}: GENERAL PLAN ADMINISTRATION & BENEFIT DEFINITIONS\n"
                "Standard administrative definitions, coordination of benefits rules, timely filing windows (180 days), "
                "and ERISA internal appeal procedures. External independent review is available within 4 months of "
                "any adverse benefit determination."
            )

    _write_pdf(target_dir / "SPD_2026_Family_Gold.pdf", spd_pages)

    # 2. Explanation of Benefits (EOBs) across 2026
    eob_pages = [
        "EXPLANATION OF BENEFITS — CLAIM ID: EOB-2026-0104 | Date of Service: 2026-02-14\n"
        "Patient: Child A (Age 4) | Provider: Valley Pediatric Clinic (In-Network)\n"
        "Billed: $1,850.00 | Allowed: $1,420.00 | Applied to Deductible/OOP: $1,420.00 | Cumulative Family OOP: $1,420.00",

        "EXPLANATION OF BENEFITS — CLAIM ID: EOB-2026-0412 | Date of Service: 2026-03-22\n"
        "Patient: Child A (Age 4) | Provider: Children's Audiology Associates (In-Network)\n"
        "Line 1: CPT 92551 (Pure Tone Audiometry) — Billed: $340.00 | Allowed: $340.00 | Plan Paid: $0.00\n"
        "Line 2: CPT 92567 (Tympanometry) — Billed: $340.00 | Allowed: $340.00 | Plan Paid: $0.00\n"
        "Denial Code: CO-50 (These are non-covered services because this is not deemed a medical necessity).\n"
        "Member Responsibility Billed: $680.00",

        "EXPLANATION OF BENEFITS — CLAIM ID: EOB-2026-0622 | Date of Service: 2026-05-11\n"
        "Patient: Adult A | Facility: Regional Outpatient Surgery Center (In-Network)\n"
        "Line 1: Facility & Primary Surgeon (In-Network) — Allowed: $3,800.00 | Member OOP Applied: $3,800.00\n"
        "Line 2: Ancillary Anesthesia Assistant (Out-of-Network) — Billed: $890.00 | Allowed: $520.00 | "
        "Plan Paid: $520.00 | Balance Billed to Member: $370.00 (Remark: PR-45 Exceeds fee schedule)\n"
        "Cumulative Family OOP: $5,220.00",

        "EXPLANATION OF BENEFITS — CLAIM ID: EOB-2026-0719 | Date of Service: 2026-07-19\n"
        "Patient: Child B (Age 2) | Provider: Metro Children's Hospital (In-Network)\n"
        "Billed: $2,100.00 | Allowed: $1,280.00 | Member OOP Applied: $1,280.00\n"
        "Cumulative Family OOP Reached: $6,500.00 (100% of $6,500.00 Family Out-of-Pocket Maximum Satisfied)",

        "EXPLANATION OF BENEFITS — CLAIM ID: EOB-2026-0915 | Date of Service: 2026-09-08\n"
        "Patient: Adult B | Provider: Oakridge Specialty Clinic (In-Network)\n"
        "Billed: $3,100.00 | Allowed: $2,700.00 | Plan Paid (80%): $2,160.00 | Member Coinsurance Charged (20%): $540.00\n"
        "Note: System continued charging 20% coinsurance despite $6,500.00 Family OOP Maximum met on 2026-07-19.",
    ]
    _write_pdf(target_dir / "EOB_Ledger_2026.pdf", eob_pages)

    # 3. Itemized Provider Bill with Duplicate Emergency Facility Fee
    bill_pages = [
        "ITEMIZED HOSPITAL STATEMENT — BILL-2026-0891 | Date of Service: 2026-08-03\n"
        "Facility System: Metro Health Network (Urgent Care North -> Main Emergency Dept Transfer)\n"
        "Line 01 | Rev Code 0450 | Emergency Room Level 4 Facility Fee (Urgent Care Intake) | $1,250.00\n"
        "Line 02 | Rev Code 0450 | Emergency Room Level 4 Facility Fee (Main ED Transfer)    | $1,250.00\n"
        "Line 03 | CPT 99284     | Emergency Dept Physician Evaluation                        | $480.00\n"
        "Total Statement Balance: $2,980.00 (Both Rev Code 0450 facility charges billed to member)",
    ]
    _write_pdf(target_dir / "Itemized_Bill_2026_0891.pdf", bill_pages)

    # 4. Clinical After-Visit Summary (AVS) proving referral & medical necessity
    avs_pages = [
        "AFTER-VISIT SUMMARY (AVS) — Date: 2026-03-18\n"
        "Patient: Child A (Age 4) | Clinician: Dr. Elena Vance, MD (In-Network Pediatrics)\n"
        "Assessment: Mild expressive speech delay noted during 4-year wellness exam.\n"
        "Order Placed: Referral to Children's Audiology Associates for CPT 92551 (Pure Tone Audiometry) "
        "and CPT 92567 (Tympanometry) prior to speech therapy evaluation.",
    ]
    _write_pdf(target_dir / "AVS_2026_03_18_Pediatrics.pdf", avs_pages)

    return target_dir
