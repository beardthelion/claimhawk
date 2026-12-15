# Demo: auditing a 3.3M-token household archive

What this shows: the four planted billing errors from `claimhawk demo`, buried in seven years of a household's insurance paperwork, packed into one page-anchored bundle and audited by Savant in a single prompt. A TF-IDF retriever over the same bundle is the baseline.

Environment: 2026-12-14, 8-vCPU Linux box, model `subq-savant-1.4`, `SUBQ_API_KEY` set.

```bash
claimhawk demo --scale 3.3M --out-dir archive --bundle-out scale.hawk
claimhawk bench --bundle scale.hawk --out rag.json
claimhawk bench --bundle scale.hawk --k 20
claimhawk bench --bundle scale.hawk --live --out savant.json
```

| Step | Result |
| :--- | :--- |
| Generate and pack | 21 s. 40 PDFs, 3,545 pages, 3,337,217 tokens (o200k_base). Prefix SHA-256 `47945be0...b461ef77`, identical on a second run with the default seed 2026 |
| Archive | the 4 demo documents (102 pages) plus 3,443 filler pages: SPDs for 2021 to 2025, formularies for 2019 to 2025, a 2026 provider directory, EOB ledgers for 2019 to 2025, 2026 dental and vision EOBs, itemized statements and visit notes for 2019 to 2025 |
| Where the evidence sits (token offset) | 2026 SPD pages 12, 48, 73, 91: about 667k to 675k. 2026 EOB pages 2 to 5: about 1.87M. Duplicate-fee bill: about 2.01M. Audiology referral note: about 2.68M |
| TF-IDF, top 4 chunks | 2 of 10 evidence passages with a question written per error, 0 of 4 errors fully evidenced; 0 of 10 with the dashboard question |
| TF-IDF, top 20 chunks | the same: 2 of 10, 0 of 4, 0 of 10 |
| Savant audit | 4 of 4 planted errors, $2,840 total stated, 10 of 10 required page citations, no citation to a page that does not exist |
| Prompt | 3,387,037 prompt tokens (SubQ's count), 0 cached, 17,183 output, 215.5 s to first token, 238.6 s total, about $0.35 at list price |

The four findings, as cited in the answer:

- $680 pediatric audiology denial: `[EOB_Ledger_2026.pdf:p2]` (CO-50), against the rider at `[SPD_2026_Family_Gold.pdf:p48]` and the referral at `[AVS_2026_03_18_Pediatrics.pdf:p1]`.
- $1,250 duplicate facility fee: two revenue code 0450 lines at `[Itemized_Bill_2026_0891.pdf:p1]`, against `[SPD_2026_Family_Gold.pdf:p73]`.
- $540 coinsurance after the out-of-pocket maximum: `[EOB_Ledger_2026.pdf:p5]`, maximum met at `[EOB_Ledger_2026.pdf:p4]`, rule at `[SPD_2026_Family_Gold.pdf:p12]`.
- $370 balance bill: `[EOB_Ledger_2026.pdf:p3]`, against `[SPD_2026_Family_Gold.pdf:p91]`.

The model also worked through the filler. It reported that 2019 to 2025 held nothing recoverable, citing the year-by-year maximums in the older SPDs and ledgers, the single 0450 fee on every filler statement, the $0.00 member share on filler denials and the "no balance bill" notes, and it set the dental and vision EOBs aside because they do not count toward the medical maximum. It flagged one open question, whether the $3,800 applied to the out-of-pocket total on the May 2026 surgery EOB was too high, and kept it out of the total because the EOBs do not split deductible from coinsurance.

Worth knowing:

- SubQ counted 1.5% more than the local bundle count, system prompt and question included. The packer's default budget (3,420,000, 95% of 3.6M) leaves room for that.
- The call was not cached, so the cost above is the full price. The same command run again about 20 minutes later, for the README recording, was cached: 3,387,008 of 3,387,037 prompt tokens, 13,535 output, 117.4 s to first token, 140.1 s total, about $0.04, and again found all four errors with 10 of 10 citations.
- The API allows 5,000,000 input tokens per minute, so a second large pass right after the first can be rate-limited.

## Earlier run (2026-12-13, not reproducible)

Before `--scale` existed, a hand-built archive (the four demo documents plus about 16,000 filler pages, 21,902 page anchors) was audited once and all four errors were found with the correct pages, using 4,074,093 prompt tokens and 225.5 s to first token (about $0.41). Its size was first reported as 2,819,495 tokens; that was the old four-characters-per-token estimate. The same bundle is 4,048,505 tokens by `o200k_base`, over the 3.6M cap, which the current packer budget would refuse. Its filler generator was not kept, which is why `--scale` replaces it.
