# ClaimHawk

Zero-RAG medical and insurance EOB auditor for SubQ Savant 1.4. Built for SubQ ContextMax (`#BuiltWithSavant`).

## 3.3M tokens, one prompt, four errors found

![Terminal recording: claimhawk demo --scale 3.3M, then a live Savant audit of the whole bundle](docs/media/scale.gif)

A real session, recorded 2026-12-15 with [asciinema](https://asciinema.org) and rendered with agg ([`scale.mp4`](docs/media/scale.mp4) is the same recording). Pauses are cut to 2 s: generating and packing the archive took about 27 s and the Savant call 140 s, as its telemetry line shows. That call hit SubQ's prompt cache: 3,387,008 of 3,387,037 prompt tokens cached, 117.4 s to first token, about $0.04.

```bash
claimhawk demo --scale 3.3M --out-dir archive --bundle-out scale.hawk   # seeded, about 20 s, no API key
claimhawk bench --bundle scale.hawk --live                              # baseline, then one scored Savant audit
```

`--scale` writes the four demo documents unchanged and surrounds them with seven years of the same household's paperwork: earlier SPDs, formularies, a provider directory, EOB ledgers, itemized statements and visit notes. The filler reuses the planted errors' vocabulary (CO-50 denials, revenue code 0450, coinsurance, out-of-network anesthesia) in claims that are correct, so the real evidence has look-alikes. The same seed and size give the same bundle (identical SHA-256).

Measured 2026-12-14 (seed 2026, 8-vCPU Linux box, `subq-savant-1.4`):

| | |
|---|---|
| Archive | 40 PDFs, 3,545 pages (102 demo pages, 3,443 filler), 3,337,217 tokens (o200k_base), generated and packed in 21 s |
| Distance | Each error's evidence is spread across the bundle: the 2026 SPD rules sit near token 670k, the 2026 EOBs near 1.87M, the duplicate-fee bill near 2.01M and the audiology referral note near 2.68M |
| TF-IDF baseline | 2 of 10 evidence passages with a question written per error, 0 of 4 errors fully evidenced. 0 of 10 with the dashboard question. Same result at top 20 chunks as at top 4 |
| Embedding baseline (bge-small-en-v1.5 ONNX, CPU) | 2 of 10 evidence passages with a question per error, 0 of 4 errors fully evidenced. 0 of 10 with the dashboard question. Same at top 4 and top 20. Embedding the archive took about 21 minutes |
| Savant, one audit call | 4 of 4 planted errors, the $2,840 total, all 10 required pages cited, no citation to a page that does not exist |
| Prompt | 3,387,037 tokens as counted by SubQ, 0 cached, 17,183 output tokens, 215.5 s to first token, 238.6 s total, about $0.35 at list price |
| Same bundle, same question, about 20 minutes later (the recording) | 3,387,008 of 3,387,037 prompt tokens cached, 13,535 output tokens, 117.4 s to first token, 140.1 s total, about $0.04. Again 4 of 4 errors, $2,840, 10 of 10 citations |

Savant also reported that 2019 to 2025 held nothing recoverable, citing the filler's single 0450 fees, $0.00 member share on its denials and the "no balance bill" notes, and flagged one 2026 deductible question it could not settle from the documents, kept out of its total. Run output: `docs/DEMO.md`.

**Repeat runs (2026-12-15, same bundle, same question).** Of four fully logged repeats, three found 4 of 4 errors and stated the $2,840 total; one found 1 of 4 and answered in 557 output tokens (18.7 s, 100% cached). In the first run, which was uncached ($0.3414, 141 s to first token) and only partly logged, a citation pointed at a page that does not exist (`EOO_Ledger_2026.pdf:p4`). So 4 of 4 is typical on this archive but not dependable, and a citation can be wrong even when the findings are right. Cached repeats cost $0.034 to $0.043.

The 11k-token demo below is where retrieval does fine. The scale archive is where it stops working.

![Terminal demo of the 11k-token archive: claimhawk demo, then a live benchmark](docs/media/demo.gif)

[`demo.mp4`](docs/media/demo.mp4) is the same recording at full quality.

`claimhawk ui` opens the dashboard below on 127.0.0.1:9999 ([`ui.mp4`](docs/media/ui.mp4) shows it in motion).

![ClaimHawk dashboard: bundle ledger, question, and the baseline beside Savant](docs/media/ui.png)

## What it does

A family's plan documents, EOBs, itemized bills and visit notes are packed into one page-anchored bundle (`.hawk`), and Savant audits the whole thing in a single prompt. A denial code on a 2026 EOB (`CO-50`, `PR-96`) only proves a wrongful denial when read against a coverage rider buried in the plan document, so chunked retrieval tends to miss the pair.

1. **Packer (`claimhawk pack`).** Extracts text per page with anchors like `[SPD_2026_Family_Gold.pdf:p48]` into four layers: plan rules, EOBs, itemized bills, clinical notes. A file lands in a layer by whole words in its path below the archive folder (`spd`, `eob`, `claim`, `bill`, `invoice`, `statement`, and so on); anything else goes to clinical notes. Token counts use tiktoken's `o200k_base`. The default budget is 3,420,000 tokens, 95% of Savant's 3.6M context, because SubQ's tokenizer is unpublished and counts a little higher: 4,074,093 prompt tokens for a bundle this counts at 4,048,505, and 3,387,037 for the 3,337,217-token scale bundle (both including the system prompt and question). Files are packed in path order; one that would pass the budget is skipped and listed, and a bundle whose final count is still over is refused. The API allows 5,000,000 input tokens per minute for `subq-savant-1.4`, so two large calls back to back can draw a 429.
2. **Prefix caching.** The archive is the static start of every prompt and the question comes last, so repeated questions can hit SubQ's prompt cache. See the measurements below for what has actually been observed.
3. **Synthetic demo and benchmark (`claimhawk demo`, `claimhawk bench`, `claimhawk ui`).** The demo generates a multi-page PDF archive with four planted errors totalling $2,840, and `--scale` grows it to millions of tokens. `bench` scores a TF-IDF chunk-retrieval baseline, and with `--live` one Savant audit, against those errors.

## Quickstart

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
export SUBQ_API_KEY="your_subq_key"

claimhawk demo                     # synthetic PDFs plus bundle.hawk
claimhawk demo --scale 3.3M --out-dir archive --bundle-out scale.hawk   # the same errors in a 3.3M-token archive
claimhawk audit --bundle bundle.hawk   # findings, then appeal letters built from them
claimhawk bench --live             # score a live audit against the planted errors
claimhawk bench --retriever embed   # optional dense baseline: pip install -e ".[embed]"
claimhawk ui --bundle bundle.hawk  # local dashboard on http://127.0.0.1:9999
pytest
```

tiktoken downloads the `o200k_base` encoding the first time it counts tokens, so the first `demo`, `pack` or `pytest` run needs network access. It is cached after that.

`bundle.hawk` holds your documents as plain text and is written readable by you only. `ask`, `audit`, `bench --live` and the dashboard send the whole bundle to the SubQ API. The demo data is synthetic.

The dashboard also takes documents directly: drop PDFs, TXT or MD files on it and press `Pack archive`. They are packed on your machine into the bundle being served, so no CLI is needed to add them, and a later upload keeps the earlier ones. Each document is listed under the drop zone with an `×` to remove it and `Start over` to clear the archive. The sources are kept next to the bundle as `<bundle>.archive`.

## Measured on the small demo (2026-12-13)

| | |
|---|---|
| Bundle size | 10,964 tokens (o200k_base), 11,741 prompt tokens as counted by SubQ (includes the system prompt and the question) |
| Audit, first call | 76.7 s, 10,445 output tokens, about $0.006 at list price |
| Same prompt again | 99.2% of the prompt cached, 37 to 42 s, about $0.003 |
| Same bundle, different question | The appeal pass after the audit (13,702 prompt tokens, bundle first) showed 0 cached tokens. One observation, cause not investigated |
| Planted errors found | 4 of 4 in two scored runs, every required page cited, no citation to a page that does not exist |
| Retrieval baseline, top 4 chunks | 10 of 10 evidence passages with a question written per error, 8 of 10 with the dashboard question (2 of 4 errors fully evidenced) |

The small demo bundle is about 44 KB, so four chunks already cover a large share of it and retrieval keeps up. It shows the pipeline and the scoring; the scale run above is the long-context test. The retrieval baseline returns chunks and does not write an answer.

## Not yet shown

- **A different question on a cached prefix at scale.** Pricing is $0.10 per 1M input tokens and $0.01 per 1M cached. Repeating the same 3.39M-token audit about 20 minutes later was 100% cached and cost about $0.04 instead of $0.35. Whether a different question after the same bundle also hits the cache at this size has not been measured; on the small demo, the appeal pass did not.
- **How long a cached prefix stays warm.** At least about 20 minutes in one observation. Longer gaps not measured.

## License

MIT
