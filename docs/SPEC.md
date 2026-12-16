# ClaimHawk: project idea and technical specification

Zero-RAG medical and insurance EOB forensic auditor for SubQ Savant 1.4 (`subq.ai/contextmax`).

## 1. Thesis

Every household with recurring medical care accumulates fragmented PDFs: Summary Plan Descriptions (SPDs), riders, Explanations of Benefits (EOBs), itemized UB-04/CMS-1500 bills and After-Visit Summaries (AVS).

When an insurer denies a claim, miscounts an out-of-pocket accumulator, or double-bills a code, chunked retrieval can fail for two reasons:

- Policy rules and claim line items share little vocabulary. A denial code (`CO-50`) overlaps little with an exception clause deep in an SPD.
- Cross-referencing needs global state. Duplicate facility fees across dates of service or a deductible reset need every EOB, bill and plan rule in view at once.

ClaimHawk packs page-anchored documents into one `.hawk` bundle (capped at 3,600,000 estimated tokens) and streams audit queries to `subq-savant-1.4`. At list price, cached input is $0.01 per 1M tokens and uncached is $0.10 per 1M. Repeating the same 3.39M-token audit about 20 minutes later was fully cached (see README); whether a different question on a cached prefix hits at that size has not been measured.

## 2. Bundle layout

Four layers, in this order, each containing the documents classified into it:

1. `<layer_plan_rules>`: SPDs, riders, schedules, appeal deadlines.
2. `<layer_eobs>`: EOBs with billed, allowed, deductible and coinsurance splits and CARC/RARC denial codes.
3. `<layer_itemized_bills>`: CPT and revenue-code statements, lab bills, receipts.
4. `<layer_clinical_notes>`: visit summaries, referrals, results.

The packer enforces one total token budget. It has no per-layer budget. Document text and file names are XML-escaped so a document cannot close its own tags. Page anchors are `[file.pdf:pN]` with N the PDF page index.

## 3. Synthetic demo archive (four planted errors, $2,840)

`claimhawk demo` writes four PDFs: a 95-page SPD, a 5-page EOB ledger, a 1-page itemized bill and a 1-page AVS. The planted errors:

1. **Wrongful pediatric rider denial ($680).** `EOB-2026-0412` (EOB ledger p2) denies CPT 92551 and 92567 under `CO-50`. SPD p48 prohibits that denial when a pediatric referral accompanies the date of service, and the AVS dated 2026-03-18 (p1) holds the referral.
2. **Duplicate emergency facility fee ($1,250).** `BILL-2026-0891` (p1) bills revenue code 0450 twice on 2026-08-03 across an urgent care to emergency department transfer. SPD p73 allows one per episode.
3. **Out-of-pocket maximum over-collection ($540).** Cumulative family out-of-pocket reaches the $6,500 maximum (SPD p12) on 2026-07-19 (`EOB-2026-0719`, p4). `EOB-2026-0915` (p5) still charges 20% coinsurance, $540.
4. **In-network balance billing ($370).** `EOB-2026-0622` (p3) shows an out-of-network anesthesia assistant balance billing $370 above the allowed amount at an in-network facility. SPD p91 prohibits it.

`claimhawk bench` and `src/claimhawk/truth.py` hold the evidence pages for each error and score answers against them. A finding counts when its exact dollar amount appears within 500 characters of its claim id or of a code that only that error involves.
