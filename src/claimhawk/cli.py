from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
import typer
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from claimhawk.demo_generator import generate_synthetic_archive
from claimhawk.packer import HawkBundle, PackError, build_hawk_bundle
from claimhawk.prompts import AUDIT_PROMPT, DASHBOARD_QUESTION, appeal_prompt
from claimhawk.rag_baseline import ChunkedRagBaseline
from claimhawk.subq_client import SubqError, SubqTelemetry, query_savant
from claimhawk.truth import PLANTED, TOTAL, rag_recall, score_answer

app = typer.Typer(
    name="claimhawk",
    help="ClaimHawk: Zero-RAG Multi-Year Medical & Insurance EOB Forensic Auditor (SubQ Savant 1.4)",
)


def _fail(exc: Exception) -> "typer.Exit":
    typer.echo(f"error: {exc}", err=True)
    return typer.Exit(1)


def _load(bundle: Path) -> HawkBundle:
    try:
        return HawkBundle.load(bundle)
    except PackError as exc:
        raise _fail(exc) from None


@app.command()
def pack(
    archive_dir: Path = typer.Argument(..., help="Directory of SPD, EOB, itemized bill, and AVS PDFs"),
    max_tokens: int = typer.Option(3_600_000, help="Maximum estimated context tokens to pack"),
    out: Path = typer.Option(Path("bundle.hawk"), help="Output .hawk bundle path"),
) -> None:
    """Pack multi-year insurance SPDs, EOBs, itemized bills, and clinical notes into a .hawk bundle."""
    typer.echo(f"Packing multi-year medical & insurance PDFs from {archive_dir}...")
    try:
        bundle = build_hawk_bundle(archive_dir, max_tokens=max_tokens)
    except PackError as exc:
        raise _fail(exc) from None
    bundle.save(out)
    st = bundle.stats
    typer.echo(f"\nSaved bundle to {out} (owner-only, {st.documents} documents)")
    typer.echo(f"  Layer 1 (Plan Rules & Riders): {st.plan_rules_tokens:>9,} est. tokens")
    typer.echo(f"  Layer 2 (EOB Claims Ledger):   {st.eob_tokens:>9,} est. tokens")
    typer.echo(f"  Layer 3 (Itemized Bills):      {st.itemized_bills_tokens:>9,} est. tokens")
    typer.echo(f"  Layer 4 (Clinical Visit Notes):{st.clinical_notes_tokens:>9,} est. tokens")
    typer.echo("  ------------------------------------------------")
    typer.echo(f"  Total Packed:                  {st.total_tokens:>9,} est. tokens (4 chars per token)")
    typer.echo(f"  Prefix SHA-256:                {st.prefix_sha256}")
    for line in st.warnings:
        typer.echo(f"warning: {line}", err=True)
    for line in st.skipped:
        typer.echo(f"skipped: {line}", err=True)


@app.command()
def demo(
    out_dir: Path = typer.Option(Path("demo_archive"), help="Folder for generated synthetic PDFs"),
    bundle_out: Path = typer.Option(Path("bundle.hawk"), help="Output .hawk bundle path"),
) -> None:
    """Generate the zero-PHI synthetic household archive (four planted errors, $2,840) and pack it."""
    generate_synthetic_archive(out_dir)
    typer.echo(f"Generated 4 multi-page PDFs in {out_dir}/")
    pack(archive_dir=out_dir, max_tokens=3_600_000, out=bundle_out)


@app.command()
def ask(
    question: str = typer.Argument(..., help="Forensic question across all EOBs, bills, notes, and SPD pages"),
    bundle: Path = typer.Option(Path("bundle.hawk"), help="Path to .hawk bundle"),
) -> None:
    """Query the multi-year medical/insurance archive via SubQ Savant 1.4."""
    loaded = _load(bundle)
    typer.echo(f"Streaming ~{loaded.stats.total_tokens:,} estimated tokens to SubQ Savant 1.4...\n")
    try:
        _, telem = query_savant(loaded.payload, question, stream_to_stdout=True)
    except SubqError as exc:
        raise _fail(exc) from None
    _print_telemetry(telem)


@app.command()
def audit(
    bundle: Path = typer.Option(Path("bundle.hawk"), help="Path to .hawk bundle"),
) -> None:
    """Run a 2-pass audit (findings, then appeal letters built from those findings)."""
    loaded = _load(bundle)
    typer.echo("\n==================== 1/2 Full-Archive Wrongful Denial, Duplicate Billing & OOP Maximum Audit ====================\n")
    try:
        findings, telem = query_savant(loaded.payload, AUDIT_PROMPT, stream_to_stdout=True)
        _print_telemetry(telem)
        typer.echo("\n==================== 2/2 Formal ERISA / Plan Appeal Letter Generator ====================\n")
        _, telem = query_savant(loaded.payload, appeal_prompt(findings), stream_to_stdout=True)
    except SubqError as exc:
        raise _fail(exc) from None
    _print_telemetry(telem)


@app.command()
def bench(
    bundle: Path = typer.Option(Path("bundle.hawk"), help="Path to the demo .hawk bundle"),
    live: bool = typer.Option(False, help="Also run one Savant audit call (costs money) and score it"),
    k: int = typer.Option(4, help="Chunks the RAG baseline retrieves"),
    out: Path | None = typer.Option(None, help="Write the full result as JSON"),
) -> None:
    """Score the RAG baseline (and optionally Savant) against the four planted errors in the demo archive."""
    loaded = _load(bundle)
    if "SPD_2026_Family_Gold.pdf" not in loaded.payload:
        raise _fail(RuntimeError("bench needs the bundle made by 'claimhawk demo'")) from None
    result: dict = {"rag": rag_recall(ChunkedRagBaseline(loaded.payload), DASHBOARD_QUESTION, k=k)}
    r = result["rag"]
    typer.echo(
        f"RAG top-{k}: evidence retrieved {r['targeted_evidence']} with a question per error "
        f"({r['targeted_complete']}/{len(PLANTED)} errors fully evidenced), "
        f"{r['generic_evidence']} with the dashboard question ({r['generic_complete']}/{len(PLANTED)})."
    )
    if live:
        try:
            answer, telem = query_savant(loaded.payload, AUDIT_PROMPT)
        except SubqError as exc:
            raise _fail(exc) from None
        score = score_answer(answer, loaded.payload)
        result["savant"] = {"answer": answer, "score": score, "telemetry": telem.to_dict()}
        typer.echo(f"Savant: found {score['found']}/{score['planted']} planted errors, total ${TOTAL:,} stated: {score['total_stated']}")
        for key, v in score["errors"].items():
            typer.echo(f"  {key}: found={v['found']} citations {v['citations_right']}/{v['citations_required']} missing={v['missing']}")
        typer.echo(f"  citations to pages that do not exist: {score['bad_citations'] or 'none'}")
        _print_telemetry(telem)
    if out:
        out.write_text(json.dumps(result, indent=2), encoding="utf-8")


class CompareReq(BaseModel):
    # Module level on purpose: with postponed annotations FastAPI cannot resolve a locally
    # defined body model, and /api/compare answers 422 to every request.
    question: str


def make_web_app(loaded: HawkBundle, port: int) -> FastAPI:
    rag = ChunkedRagBaseline(loaded.payload, chunk_chars=2048)
    web = FastAPI(title="ClaimHawk")
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @web.middleware("http")
    async def local_only(request: Request, call_next):
        # Every /api/compare call sends the whole archive to a paid API, so a web page the
        # user happens to visit must not be able to drive it (DNS rebinding or cross-site POST).
        origin = request.headers.get("origin")
        if request.headers.get("host") not in hosts or (origin and origin.removeprefix("http://") not in hosts):
            return JSONResponse({"error": "forbidden"}, status_code=403)
        return await call_next(request)

    @web.get("/", response_class=HTMLResponse)
    def index() -> str:
        return DASHBOARD_HTML

    @web.get("/api/stats")
    def stats() -> dict:
        s = loaded.stats
        return {
            "plan_rules_tokens": s.plan_rules_tokens,
            "eob_tokens": s.eob_tokens,
            "itemized_bills_tokens": s.itemized_bills_tokens,
            "clinical_notes_tokens": s.clinical_notes_tokens,
            "total_tokens": s.total_tokens,
            "prefix_sha256": s.prefix_sha256,
        }

    @web.post("/api/compare")
    def compare(req: CompareReq) -> dict:
        rag_hits = rag.search(req.question, k=4)
        if not os.environ.get("SUBQ_API_KEY"):
            return {
                "rag_chunks": rag_hits,
                "savant_answer": "SUBQ_API_KEY not set. Export SUBQ_API_KEY to stream live SubQ Savant 1.4 audits.",
                "telemetry": SubqTelemetry().to_dict(),
            }
        try:
            ans, telem = query_savant(loaded.payload, req.question, stream_to_stdout=False)
        except (SubqError, httpx.HTTPError) as exc:
            return {
                "rag_chunks": rag_hits,
                "savant_answer": f"Savant call failed: {exc}",
                "telemetry": SubqTelemetry().to_dict(),
            }
        return {"rag_chunks": rag_hits, "savant_answer": ans, "telemetry": telem.to_dict()}

    return web


@app.command()
def ui(
    bundle: Path = typer.Option(Path("bundle.hawk"), help="Path to .hawk bundle"),
    port: int = typer.Option(9999, help="Local port for web dashboard"),
) -> None:
    """Launch the split-screen ClaimHawk Web Dashboard (Chunked RAG vs. SubQ Savant 1.4)."""
    if not bundle.exists():
        demo_dir = Path("demo_archive")
        typer.echo(f"{bundle} not found, generating the synthetic demo in {demo_dir}/")
        generate_synthetic_archive(demo_dir)
        loaded = build_hawk_bundle(demo_dir)
        loaded.save(bundle)
    else:
        loaded = _load(bundle)

    typer.echo(f"ClaimHawk Web Dashboard running at http://127.0.0.1:{port}")
    uvicorn.run(make_web_app(loaded, port), host="127.0.0.1", port=port, log_level="warning")


def _print_telemetry(t: SubqTelemetry) -> None:
    hit_pct = (t.cached_tokens / t.prompt_tokens * 100.0) if t.prompt_tokens else 0.0
    typer.echo(
        f"\n\033[36m[Telemetry] Prompt: {t.prompt_tokens:,} tok | Cached: {t.cached_tokens:,} tok ({hit_pct:.1f}%) "
        f"| Output: {t.completion_tokens:,} tok | TTFT: {t.ttft_ms/1000:.1f}s | Total: {t.total_duration_ms/1000:.1f}s "
        f"| Est. Cost: ${t.estimated_cost_usd:.4f}\033[0m"
    )


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>ClaimHawk - SubQ Savant 1.4 Medical & EOB Forensic Auditor</title>
  <style>
    body { font-family: system-ui, -apple-system, sans-serif; background: #0b1120; color: #e2e8f0; margin: 0; padding: 24px; }
    h1 { color: #34d399; margin-bottom: 4px; }
    .sub { color: #94a3b8; margin-bottom: 20px; font-size: 14px; }
    .grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 12px; margin-bottom: 20px; }
    .card { background: #111827; border: 1px solid #1f2937; border-radius: 10px; padding: 14px; }
    .num { font-size: 20px; font-weight: 700; color: #6ee7b7; margin-top: 4px; }
    .row { display: flex; gap: 10px; margin-bottom: 20px; }
    input { flex: 1; background: #111827; border: 1px solid #374151; color: #f8fafc; padding: 12px; border-radius: 8px; font-size: 14px; }
    button { background: #059669; color: white; border: none; padding: 12px 20px; border-radius: 8px; cursor: pointer; font-weight: 600; }
    .split { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
    pre { white-space: pre-wrap; background: #070b14; padding: 14px; border-radius: 8px; border: 1px solid #1f2937; max-height: 460px; overflow-y: auto; font-size: 12.5px; line-height: 1.5; }
    .badge { display: inline-block; padding: 3px 9px; border-radius: 5px; font-size: 11px; font-weight: 600; margin-bottom: 8px; }
    .rag { background: #7f1d1d; color: #fecaca; }
    .sav { background: #064e3b; color: #a7f3d0; }
  </style>
</head>
<body>
  <h1>CLAIMHAWK // SubQ Savant 1.4</h1>
  <div class="sub">Zero-RAG Multi-Year Medical & Insurance EOB Forensic Auditor - SPDs + EOBs + Itemized Bills + Clinical Notes</div>
  <div class="grid" id="stats"></div>
  <div class="row">
    <input id="q" value="Find every wrongful denial, duplicate facility charge, balance bill, and OOP max error across our entire 2026 archive, cite exact PDF pages, and total the recoverable dollars." />
    <button onclick="runCompare()">Audit Full Archive</button>
  </div>
  <div class="split">
    <div class="card">
      <span class="badge rag">BASELINE: 512-Token Chunked Top-K RAG</span>
      <pre id="ragOut">Click "Audit Full Archive" to compare...</pre>
    </div>
    <div class="card">
      <span class="badge sav">CLAIMHAWK: SubQ Savant 1.4 (Full PDF Archive + Prefix Cache)</span>
      <div id="telem" class="sub"></div>
      <pre id="savOut">Ready.</pre>
    </div>
  </div>
  <script>
    async function loadStats() {
      const s = await (await fetch('/api/stats')).json();
      document.getElementById('stats').innerHTML = `
        <div class="card"><div>Layer 1: SPD & Riders</div><div class="num">${s.plan_rules_tokens.toLocaleString()} tok</div></div>
        <div class="card"><div>Layer 2: EOB Ledger</div><div class="num">${s.eob_tokens.toLocaleString()} tok</div></div>
        <div class="card"><div>Layer 3: Itemized Bills</div><div class="num">${s.itemized_bills_tokens.toLocaleString()} tok</div></div>
        <div class="card"><div>Layer 4: Clinical Notes</div><div class="num">${s.clinical_notes_tokens.toLocaleString()} tok</div></div>
      `;
    }
    async function runCompare() {
      document.getElementById('ragOut').textContent = 'Retrieving top-K chunks...';
      document.getElementById('savOut').textContent = 'Streaming forensic audit from SubQ Savant 1.4...';
      const res = await (await fetch('/api/compare', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: document.getElementById('q').value })
      })).json();
      document.getElementById('ragOut').textContent = res.rag_chunks.join('\n\n---\n\n');
      document.getElementById('savOut').textContent = res.savant_answer;
      const t = res.telemetry;
      document.getElementById('telem').textContent =
        `Prompt: ${t.prompt_tokens} tok | Cached: ${t.cached_tokens} tok | TTFT: ${(t.ttft_ms/1000).toFixed(1)}s | Est. Cost: $${t.estimated_cost_usd.toFixed(4)}`;
    }
    loadStats();
  </script>
</body>
</html>
"""
