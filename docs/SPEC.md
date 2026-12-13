# ClaimHawk — Project Idea & Technical Specification

> **Zero-RAG Multi-Year Medical & Insurance EOB Forensic Auditor Powered by SubQ Savant 1.4 (`subq.ai/contextmax`)**

## 1. Executive Summary & Core Thesis
Every household with recurring medical, dental, pediatric, or specialist care accumulates thousands of pages of fragmented PDFs: Summary Plan Descriptions (SPDs), preventive riders, Explanation of Benefits (EOBs), itemized UB-04/CMS-1500 hospital bills, and After-Visit Summaries (AVS).

When an insurer denies a claim, miscalculates an out-of-pocket accumulator, or double-bills a CPT code, chunked vector RAG fails because:
- **Policy rules and claim line items are lexically disjoint:** An EOB denial code (`CO-50: Not medically necessary` or `PR-96: Non-covered charge`) shares almost zero embedding overlap with an exception clause in a 250-page SPD PDF.
- **Chronological cross-referencing requires global state:** Catching duplicate facility fees across dates of service, unbundled CPT codes, or deductible reset miscalculations requires holding every EOB, itemized bill, and plan rule simultaneously.

**ClaimHawk** packs up to **3,600,000 tokens** of page-anchored PDFs into a deterministic `.hawk` bundle and streams forensic queries against **SubQ Savant 1.4** (`subq-savant-1.4`). At **$0.01/1M cached input tokens**, an entire 5-year household medical and insurance archive stays warm in cache for **~$0.035 per audit**.

## 2. Four-Layer `.hawk` Context Bundle Architecture
1. **Layer 1: Plan Rules & Riders (`<layer_plan_rules>`, ~1.0M tokens)** — SPDs, Evidence of Coverage, Preventive Care Riders, Dental/Vision Schedules, Appeal Deadlines (`[spd_2025.pdf:p142]`).
2. **Layer 2: EOBs & Claims Ledger (`<layer_eobs>`, ~1.2M tokens)** — All insurer EOBs across years with billed amounts, allowed amounts, deductible/coinsurance splits, and CARC/RARC denial codes.
3. **Layer 3: Itemized Provider Bills (`<layer_itemized_bills>`, ~700K tokens)** — Hospital/clinic CPT & revenue-code statements, lab bills, and pharmacy receipts.
4. **Layer 4: Clinical & Visit Notes (`<layer_clinical_notes>`, ~600K tokens)** — After-Visit Summaries, pediatric/specialist referrals, and diagnostic results proving medical necessity.

## 3. Built-In Synthetic Multi-Year Archive (4 Planted Recoverable Errors — $2,840 Total)
To make ClaimHawk immediately runnable and verifiable by judges without exposing real PHI, `claimhawk demo` generates a multi-PDF household archive containing four realistic, multi-hop billing and coverage violations:
1. **Wrongful Preventive Pediatric Rider Denial ($680 recoverable):** EOB `EOB-2026-0412` denies CPT `92551` + `92567` pediatric audiometry/tympanometry under `CO-50`, directly violating the *Pediatric Sensory & Developmental Screening Mandate* on **Page 48** of `SPD_2026_Family_Gold.pdf` when paired with the pediatrician's speech-delay referral note in `AVS_2026_03_18.pdf`.
2. **Duplicate Emergency Facility Fee Across Transfer ($1,250 recoverable):** Itemized hospital statement `BILL-2026-0891` bills revenue code `0450` (Emergency Room Level 4) twice on the same date of service across affiliated urgent-care/ED intake, prohibited under *Single-Episode Facility Bundling* on **Page 73** of `SPD_2026_Family_Gold.pdf`.
3. **Out-of-Pocket Maximum Over-Collection ($540 recoverable):** Across six 2026 EOBs (`EOB-2026-0104` through `EOB-2026-0915`), the insurer continued applying 20% coinsurance after the family's **$6,500 In-Network Out-of-Pocket Maximum** (SPD **Page 12**) was satisfied on `2026-07-19`.
4. **In-Network Balance Billing Violation ($370 recoverable):** An out-of-network anesthesiology assistant billed `$370` above the allowed amount on an in-network outpatient procedure (`EOB-2026-0622`), violating the *No Surprises / Ancillary In-Network Rate Protection* clause on **Page 91** of `SPD_2026_Family_Gold.pdf`.
