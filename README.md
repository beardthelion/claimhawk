# ClaimHawk

Zero-RAG medical and insurance EOB auditor for SubQ Savant 1.4. Built for SubQ ContextMax (`#BuiltWithSavant`).

## What it does

A family's plan documents, EOBs, itemized bills and visit notes are packed into one page-anchored bundle (`.hawk`), and Savant audits the whole thing in a single prompt. A denial code on a 2026 EOB (`CO-50`, `PR-96`) only proves a wrongful denial when read against a coverage rider buried in the plan document, so chunked retrieval tends to miss the pair.

1. **Packer (`claimhawk pack`).** Extracts text per page with anchors like `[SPD_2026_Family_Gold.pdf:p48]` into four layers: plan rules, EOBs, itemized bills, clinical notes. A file lands in a layer by whole words in its path below the archive folder (`spd`, `eob`, `claim`, `bill`, `invoice`, `statement`, and so on); anything else goes to clinical notes. Files that cannot be read or do not fit the token budget are listed, not dropped silently. Token counts are estimates at four characters per token.
2. **Prefix caching.** The archive is the static start of every prompt and the question comes last, so repeated questions can hit SubQ's prompt cache. See the measurements below for what has actually been observed.
3. **Synthetic demo and benchmark (`claimhawk demo`, `claimhawk bench`, `claimhawk ui`).** The demo generates a multi-page PDF archive with four planted errors totalling $2,840. `bench` scores a TF-IDF chunk-retrieval baseline, and with `--live` one Savant audit, against those errors.

## Quickstart

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
export SUBQ_API_KEY="your_subq_key"

claimhawk demo                     # synthetic PDFs plus bundle.hawk
claimhawk audit --bundle bundle.hawk   # findings, then appeal letters built from them
claimhawk bench --live             # score a live audit against the planted errors
claimhawk ui --bundle bundle.hawk  # local dashboard on http://127.0.0.1:9999
pytest
```

`bundle.hawk` holds your documents as plain text and is written readable by you only. `ask`, `audit`, `bench --live` and the dashboard send the whole bundle to the SubQ API. The demo data is synthetic.

## Measured on the demo (2026-12-13)

| | |
|---|---|
| Bundle size | 10,894 estimated tokens, 11,741 prompt tokens as counted by SubQ (includes the system prompt and the question) |
| Audit, first call | 76.7 s, 10,445 output tokens, about $0.006 at list price |
| Same prompt again | 99.2% of the prompt cached, 37 to 42 s, about $0.003 |
| Same bundle, different question | The appeal pass after the audit (13,702 prompt tokens, bundle first) showed 0 cached tokens. One observation, cause not investigated |
| Planted errors found | 4 of 4 in two scored runs, every required page cited, no citation to a page that does not exist |
| Retrieval baseline, top 4 chunks | 10 of 10 evidence passages with a question written per error, 8 of 10 with the dashboard question (2 of 4 errors fully evidenced) |

The retrieval baseline returns chunks and does not write an answer. The demo bundle is about 44 KB, so four chunks already cover a large share of it. The demo shows the pipeline and the scoring. It does not show a long-context advantage.

## Not yet shown

- **Cost at multi-million tokens.** Pricing is $0.10 per 1M input tokens and $0.01 per 1M cached. A 3.6M token prompt is $0.36 uncached and $0.036 cached, plus output. In a sibling project, repeated calls at about 651k tokens were cached, and repeated calls at 3.4M to 3.6M tokens showed 0 cached tokens. A cost per query near $0.035 at that size has not been reproduced.
- **A 3.6M token archive.** The bundle cap is 3.6M estimated tokens. No archive that size has been run through ClaimHawk. The demo is about 0.3% of it.
- **How long a cached prefix stays warm.** Not measured.
