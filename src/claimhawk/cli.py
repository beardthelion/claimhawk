from __future__ import annotations

import os
from pathlib import Path
import typer
import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from claimhawk.demo_generator import generate_synthetic_archive
from claimhawk.packer import HawkBundle, build_hawk_bundle
from claimhawk.rag_baseline import ChunkedRagBaseline
from claimhawk.subq_client import SubqTelemetry, query_savant

app = typer.Typer(
    name="claimhawk",
    help="ClaimHawk: Zero-RAG Multi-Year Medical & Insurance EOB Forensic Auditor (SubQ Savant 1.4)",
)


@app.command()
def pack(
    archive_dir: Path = typer.Argument(..., help="Directory of SPD, EOB, itemized bill, and AVS PDFs"),
    max_tokens: int = typer.Option(3_600_000, help="Maximum context tokens to pack"),
    out: Path = typer.Option(Path("bundle.hawk"), help="Output .hawk bundle path"),
) -> None:
    """Pack multi-year insurance SPDs, EOBs, itemized bills, and clinical notes into a .hawk bundle."""
    typer.echo(f"Packing multi-year medical & insurance PDFs from {archive_dir}...")
    bundle = build_hawk_bundle(archive_dir, max_tokens=max_tokens)
    bundle.save(out)
    typer.echo(f"\nSaved bundle to {out}")
    typer.echo(f"  Layer 1 (Plan Rules & Riders): {bundle.stats.plan_rules_tokens:>9,} tokens")
    typer.echo(f"  Layer 2 (EOB Claims Ledger):   {bundle.stats.eob_tokens:>9,} tokens")
    typer.echo(f"  Layer 3 (Itemized Bills):      {bundle.stats.itemized_bills_tokens:>9,} tokens")
    typer.echo(f"  Layer 4 (Clinical Visit Notes):{bundle.stats.clinical_notes_tokens:>9,} tokens")
    typer.echo("  ------------------------------------------------")
    typer.echo(f"  Total Packed:                  {bundle.stats.total_tokens:>9,} tokens")
    typer.echo(f"  Prefix SHA-256:                {bundle.stats.prefix_sha256}")


@app.command()
def demo(
    out_dir: Path = typer.Option(Path("demo_archive"), help="Folder for generated synthetic PDFs"),
    bundle_out: Path = typer.Option(Path("bundle.hawk"), help="Output .hawk bundle path"),
) -> None:
    """Generate the zero-PHI synthetic multi-year medical/EOB archive ($2,840 planted errors) and pack it."""
    generate_synthetic_archive(out_dir)
    typer.echo(f"Generated 4 multi-page PDFs in {out_dir}/")
    pack(archive_dir=out_dir, max_tokens=3_600_000, out=bundle_out)


@app.command()
def ask(
    question: str = typer.Argument(..., help="Forensic question across all EOBs, bills, notes, and SPD pages"),
    bundle: Path = typer.Option(Path("bundle.hawk"), help="Path to .hawk bundle"),
) -> None:
    """Query the cached multi-year medical/insurance archive via SubQ Savant 1.4."""
    loaded = HawkBundle.load(bundle)
    typer.echo(f"Streaming {loaded.stats.total_tokens:,} estimated tokens to SubQ Savant 1.4...\n")
    _, telem = query_savant(loaded.payload, question, stream_to_stdout=True)
    _print_telemetry(telem)


@app.command()
def audit(
    bundle: Path = typer.Option(Path("bundle.hawk"), help="Path to .hawk bundle"),
) -> None:
    """Run an automated 2-pass Wrongful Denial + Duplicate Billing & OOP audit and draft appeal letters."""
    loaded = HawkBundle.load(bundle)
    sweeps = [
        (
            "1/2 Full-Archive Wrongful Denial, Duplicate Billing & OOP Maximum Audit",
            "Audit every EOB and itemized bill in <layer_eobs> and <layer_itemized_bills> against all plan rules "
            "in <layer_plan_rules> and clinical notes in <layer_clinical_notes>. Identify every wrongful denial, "
            "duplicate facility fee, balance-billing violation, and out-of-pocket maximum miscalculation. "
            "For each finding, cite exact `[filename.pdf:pN]` anchors and compute the exact recoverable dollar total.",
        ),
        (
            "2/2 Formal ERISA / Plan Appeal Letter Generator",
            "Draft formal, ready-to-send insurance appeal and billing dispute letters for every recoverable error "
            "identified above, citing exact claim IDs, dates of service, CPT/Revenue codes, and SPD page numbers.",
        ),
    ]
    for title, prompt in sweeps:
        typer.echo(f"\n==================== {title} ====================\n")
        _, telem = query_savant(loaded.payload, prompt, stream_to_stdout=True)
        _print_telemetry(telem)


@app.command()
def ui(
    bundle: Path = typer.Option(Path("bundle.hawk"), help="Path to .hawk bundle"),
    port: int = typer.Option(9999, help="Local port for web dashboard"),
) -> None:
    """Launch the split-screen ClaimHawk Web Dashboard (Chunked RAG vs. SubQ Savant 1.4)."""
    if not bundle.exists():
        demo_dir = Path("demo_archive")
        generate_synthetic_archive(demo_dir)
        loaded = build_hawk_bundle(demo_dir)
        loaded.save(bundle)
    else:
        loaded = HawkBundle.load(bundle)

    rag = ChunkedRagBaseline(loaded.payload, chunk_chars=2048)
    web = FastAPI(title="ClaimHawk")

    class CompareReq(BaseModel):
        question: str

    @web.get("/", response_class=HTMLResponse)
    def index() -> str:
        return DASHBOARD_HTML

    @web.get("/api/stats")
    def stats() -> dict:
        return {
            "plan_rules_tokens": loaded.stats.plan_rules_tokens,
            "eob_tokens": loaded.stats.eob_tokens,
            "itemized_bills_tokens": loaded.stats.itemized_bills_tokens,
            "clinical_notes_tokens": loaded.stats.clinical_notes_tokens,
            "total_tokens": loaded.stats.total_tokens,
            "prefix_sha256": loaded.stats.prefix_sha256,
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
        ans, telem = query_savant(loaded.payload, req.question, stream_to_stdout=False)
        return {
            "rag_chunks": rag_hits,
            "savant_answer": ans,
            "telemetry": telem.to_dict(),
        }

    typer.echo(f"ClaimHawk Web Dashboard running at http://127.0.0.1:{port}")
    uvicorn.run(web, host="127.0.0.1", port=port, log_level="warning")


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
  <title>ClaimHawk — SubQ Savant 1.4 Medical & EOB Forensic Auditor</title>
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
  <div class="sub">Zero-RAG Multi-Year Medical & Insurance EOB Forensic Auditor — SPDs + EOBs + Itemized Bills + Clinical Notes</div>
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
