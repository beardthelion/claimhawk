# ClaimHawk

> **Zero-RAG Multi-Year Medical & Insurance EOB Forensic Auditor Powered by SubQ Savant 1.4**

Built for **SubQ ContextMax** (`#BuiltWithSavant`) — targeting **Best Document Intelligence**, **Most Viral**, and **Grand Prize**.

## How ClaimHawk Uses SubQ Savant 1.4

Families and patients accumulate thousands of pages of Summary Plan Descriptions (SPDs), benefit riders, Explanation of Benefits (EOBs), itemized hospital bills, and clinical visit notes. Standard RAG fails on insurance audits because a denial code on a 2026 EOB (`CO-50` or `PR-96`) only proves wrongful denial when cross-referenced against a specific coverage rider buried hundreds of pages away in a 2025 SPD PDF—alongside chronological claims, deductible ledgers, and clinical notes.

ClaimHawk eliminates chunking altogether:
1. **Four-Layer `.hawk` Context Packer (`claimhawk pack`):** Extracts text with page-level anchors (`[doc.pdf:p142]`) across Plan Rules/Riders, EOB Ledgers, Itemized Provider Bills, and Clinical Visit Notes into a single deterministic context bundle (up to 3.6M tokens).
2. **Prefix Prompt Caching (`$0.01/1M` cached input):** Places the entire multi-year PDF archive at the static prompt prefix so wrongful-denial audits, duplicate-bill sweeps, and ERISA appeal drafting run for **~$0.035 per query** on `subq-savant-1.4`.
3. **Zero-PHI Synthetic Demo & Benchmark (`claimhawk demo` + `claimhawk ui`):** Generates a realistic multi-year household archive of real multi-page PDFs containing **4 planted billing/coverage errors totaling $2,840**, and compares a 512-token Top-K RAG baseline side-by-side against SubQ Savant 1.4.

## Quickstart

```bash
pip install -e .
export SUBQ_API_KEY="your_subq_key"

# 1. Generate the synthetic multi-year insurance & EOB PDF archive + pack bundle.hawk
claimhawk demo

# 2. Run the automated Wrongful Denial & Billing Forensics sweep
claimhawk audit --bundle bundle.hawk

# 3. Launch the split-screen local web dashboard (http://127.0.0.1:9999)
claimhawk ui --bundle bundle.hawk
```
