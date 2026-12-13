# Demo: auditing a 2.8M-token household archive

What this shows: a 15-document archive of plan documents, EOBs, itemized bills and visit notes is packed into one page-anchored bundle, and Savant audits all of it at once, matching denial codes against riders buried thousands of pages apart.

Environment: 2026-12-13, 4-vCPU Linux box, model `subq-savant-1.4`, `SUBQ_API_KEY` set. The archive was the four demo documents plus about 16,000 pages of generated filler, so the planted errors sit in a real haystack.

```bash
claimhawk pack /tmp/hawk_36 --out /tmp/hawk_36.hawk
claimhawk audit --bundle /tmp/hawk_36.hawk
```

| Step | Result |
| :--- | :--- |
| Pack | 2,819,495 tokens, 28.6 s, 144 MiB |
| Anchors | 21,902 page anchors, every one within its PDF's page count |
| Audit, first pass | 4,074,093 prompt tokens, 9,550 output, 225.5 s to first token, 254.1 s total, about $0.41 |
| Findings | all four planted errors, each with the controlling SPD page and the bill or EOB page that carries the amount |
| Appeal pass | drew a 429 (5M input tokens per minute); the client now retries it |

The four findings were the $680 pediatric denial (`SPD p48` against the CO-50 denial and the referral note), the $1,250 duplicate facility fee (`SPD p73` against two revenue-code 0450 lines), the $540 coinsurance after the out-of-pocket maximum was met (`SPD p12` against the 2026-07-19 EOB), and the $370 in-network balance bill (`SPD p91`).

The model also triaged the filler honestly: it said the bulk EOB and bill rows carried no claim IDs tied to this household and that it would not invent violations from them.

Worth knowing:

- The prompt was 4.07M tokens against a 2.82M local count. Counting with `o200k_base` is within 0.6% of SubQ's figure; the earlier four-characters-per-token estimate was 44% low, which is why the packer now uses the tokenizer.
- The prefix was not cached (0 cached tokens), so the cost above is the full price.
- The API allows 5,000,000 input tokens per minute, so a second large pass right after the first can be rate-limited.
