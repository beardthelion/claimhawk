from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path
from xml.sax.saxutils import quoteattr

import httpx
import typer
import uvicorn
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from claimhawk.dashboard import DASHBOARD_HTML
from claimhawk.demo_generator import generate_synthetic_archive
from claimhawk.haystack import DEFAULT_SEED, generate_haystack, parse_scale
from claimhawk.packer import DEFAULT_MAX_TOKENS, SUFFIXES, HawkBundle, PackError, build_hawk_bundle
from claimhawk.prompts import AUDIT_PROMPT, DASHBOARD_QUESTION, appeal_prompt
from claimhawk.rag_baseline import ChunkedRagBaseline
from claimhawk.subq_client import SubqError, SubqTelemetry, query_savant
from claimhawk.truth import AVS, BILL, EOB, PLANTED, SPD, TOTAL, rag_recall, score_answer

CORE_DOCS = (SPD, EOB, BILL, AVS)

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
    max_tokens: int = typer.Option(
        DEFAULT_MAX_TOKENS,
        help="Token budget, counted with o200k_base. The default is 95% of Savant's 3.6M context, leaving room "
        "for the prompt and tokenizer drift. Files that would exceed it are skipped and listed.",
    ),
    out: Path = typer.Option(Path("bundle.hawk"), help="Output .hawk bundle path"),
) -> None:
    """Pack multi-year insurance SPDs, EOBs, itemized bills, and clinical notes into a .hawk bundle."""
    _pack(archive_dir, max_tokens, out)


def _pack(archive_dir: Path, max_tokens: int, out: Path) -> HawkBundle:
    typer.echo(f"Packing multi-year medical & insurance PDFs from {archive_dir}...")
    try:
        bundle = build_hawk_bundle(archive_dir, max_tokens=max_tokens)
    except PackError as exc:
        raise _fail(exc) from None
    bundle.save(out)
    st = bundle.stats
    typer.echo(f"\nSaved bundle to {out} (owner-only, {st.documents} documents)")
    typer.echo(f"  Layer 1 (Plan Rules & Riders): {st.plan_rules_tokens:>9,} tokens")
    typer.echo(f"  Layer 2 (EOB Claims Ledger):   {st.eob_tokens:>9,} tokens")
    typer.echo(f"  Layer 3 (Itemized Bills):      {st.itemized_bills_tokens:>9,} tokens")
    typer.echo(f"  Layer 4 (Clinical Visit Notes):{st.clinical_notes_tokens:>9,} tokens")
    typer.echo("  ------------------------------------------------")
    typer.echo(f"  Total Packed:                  {st.total_tokens:>9,} tokens (o200k_base)")
    typer.echo(f"  Prefix SHA-256:                {st.prefix_sha256}")
    for line in st.warnings:
        typer.echo(f"warning: {line}", err=True)
    for line in st.skipped:
        typer.echo(f"skipped: {line}", err=True)
    return bundle


@app.command()
def demo(
    out_dir: Path = typer.Option(Path("demo_archive"), help="Folder for generated synthetic PDFs"),
    bundle_out: Path = typer.Option(Path("bundle.hawk"), help="Output .hawk bundle path"),
    scale: str | None = typer.Option(
        None,
        help="Grow the archive to about this many tokens (e.g. 3.3M, 500k) with seeded years of filler "
        "around the same four planted errors",
    ),
    seed: int = typer.Option(DEFAULT_SEED, help="Filler seed for --scale; the same seed and size give the same archive"),
) -> None:
    """Generate the zero-PHI synthetic household archive (four planted errors, $2,840) and pack it."""
    if scale is None:
        generate_synthetic_archive(out_dir)
        typer.echo(f"Generated 4 multi-page PDFs in {out_dir}/")
        _pack(out_dir, DEFAULT_MAX_TOKENS, bundle_out)
        return
    try:
        target = parse_scale(scale)
        if target > DEFAULT_MAX_TOKENS:
            raise ValueError(f"--scale {target:,} is over the {DEFAULT_MAX_TOKENS:,} token budget")
        made = generate_haystack(out_dir, target, seed=seed)
    except ValueError as exc:
        raise _fail(exc) from None
    typer.echo(
        f"Generated the 4 demo PDFs plus {len(made['files'])} filler PDFs ({made['filler_pages']:,} pages, "
        f"seed {seed}) in {out_dir}/"
    )
    bundle = _pack(out_dir, DEFAULT_MAX_TOKENS, bundle_out)
    missing = [e for e in CORE_DOCS if f"<document name={quoteattr(e)}" not in bundle.payload]
    if missing:
        raise _fail(RuntimeError(f"planted documents did not fit the budget: {', '.join(missing)}")) from None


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
    retriever: str = typer.Option("tfidf", help="Retrieval baseline to score: tfidf, or embed (needs the [embed] extra)"),
    out: Path | None = typer.Option(None, help="Write the full result as JSON"),
) -> None:
    """Score the RAG baseline (and optionally Savant) against the four planted errors in the demo archive."""
    loaded = _load(bundle)
    if "SPD_2026_Family_Gold.pdf" not in loaded.payload:
        raise _fail(RuntimeError("bench needs the bundle made by 'claimhawk demo'")) from None
    if retriever not in ("tfidf", "embed"):
        raise _fail(ValueError(f"unknown retriever {retriever!r}: use tfidf or embed")) from None
    if retriever == "embed":
        from claimhawk.embed_baseline import EmbeddingRagBaseline

        try:
            rag = EmbeddingRagBaseline(loaded.payload)
        except ImportError as exc:
            raise _fail(exc) from None
    else:
        rag = ChunkedRagBaseline(loaded.payload)
    result: dict = {"retriever": retriever, "rag": rag_recall(rag, DASHBOARD_QUESTION, k=k)}
    r = result["rag"]
    typer.echo(
        f"RAG top-{k} ({retriever}): evidence retrieved {r['targeted_evidence']} with a question per error "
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


class RemoveReq(BaseModel):
    name: str


MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_UPLOAD_BYTES = 250 * 1024 * 1024


class _Served:
    """The bundle the dashboard serves, swapped in place after an upload."""

    def __init__(self, bundle: HawkBundle, path: Path | None) -> None:
        self.bundle = bundle
        self.path = path
        # Source documents from earlier uploads, so a second upload adds to them instead of
        # replacing them. A bundle packed by the CLI has none, and the first upload starts it.
        self.archive = path.with_name(f"{path.name}.archive") if path is not None else None
        self.rag = ChunkedRagBaseline(bundle.payload, chunk_chars=2048)


def _save_uploads(files: list[UploadFile], archive: Path) -> str | None:
    """Write the uploads into archive/ under sanitized names. Returns an error, or None."""
    total = 0
    seen = {p.name for p in archive.iterdir() if p.is_file()}
    for item in files:
        # The browser sends whatever the client put in the filename, so keep only the last
        # component: "../../.ssh/authorized_keys" must not choose where we write.
        name = Path(item.filename or "").name
        if not name:
            return "one of the files has no name"
        if Path(name).suffix.lower() not in SUFFIXES:
            return f"{name}: only {', '.join(sorted(SUFFIXES))} files are packed"
        stem, suffix = Path(name).stem, Path(name).suffix
        n = 1
        while name in seen:  # two "eob.pdf" from different folders must not overwrite
            n += 1
            name = f"{stem}-{n}{suffix}"
        seen.add(name)

        size = 0
        target = archive / name
        with target.open("wb") as fh:
            while chunk := item.file.read(1 << 20):
                size += len(chunk)
                total += len(chunk)
                if size > MAX_FILE_BYTES or total > MAX_UPLOAD_BYTES:
                    return f"{name}: uploads are capped at {MAX_UPLOAD_BYTES // (1024 * 1024)} MB total"
                fh.write(chunk)
        target.chmod(0o600)  # claims data, even mid-pack
    return None


def _pack_and_serve(served: "_Served", staging: Path) -> dict:
    """Pack staging/ into the served bundle. Raises PackError, changes nothing on failure."""
    packed = build_hawk_bundle(staging)
    if served.path is not None:
        packed.save(served.path)
    if served.archive is not None:
        # Keep the packed sources for the next upload, and only once the pack succeeded.
        old = served.archive.with_name(f"{served.archive.name}.old")
        shutil.rmtree(old, ignore_errors=True)
        if served.archive.exists():
            served.archive.rename(old)
        shutil.copytree(staging, served.archive)
        shutil.rmtree(old, ignore_errors=True)
    served.bundle = packed
    served.rag = ChunkedRagBaseline(packed.payload, chunk_chars=2048)
    s = packed.stats
    return {
        "documents": s.documents,
        "total_tokens": s.total_tokens,
        "skipped": s.skipped,
        "warnings": s.warnings,
    }


def _archive_names(served: "_Served") -> list[str]:
    if served.archive is None or not served.archive.is_dir():
        return []
    return sorted(p.name for p in served.archive.iterdir() if p.is_file())


def make_web_app(loaded: HawkBundle, port: int, bundle_path: Path | None = None) -> FastAPI:
    served = _Served(loaded, bundle_path)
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
        s = served.bundle.stats
        return {
            "plan_rules_tokens": s.plan_rules_tokens,
            "eob_tokens": s.eob_tokens,
            "itemized_bills_tokens": s.itemized_bills_tokens,
            "clinical_notes_tokens": s.clinical_notes_tokens,
            "total_tokens": s.total_tokens,
            "documents": s.documents,
            "prefix_sha256": s.prefix_sha256,
        }

    @web.post("/api/upload")
    def upload(files: list[UploadFile] = File(...)) -> JSONResponse:
        """Pack uploaded documents into the served bundle, so the CLI is not needed to add them."""
        staging = Path(tempfile.mkdtemp(prefix="claimhawk-upload-"))
        try:
            # Pack the union of earlier uploads and this one. A failed upload leaves both
            # the bundle and the kept sources as they were.
            if served.archive is not None and served.archive.is_dir():
                for source in served.archive.iterdir():
                    if source.is_file():
                        shutil.copy2(source, staging / source.name)
            error = _save_uploads(files, staging)
            if error:
                return JSONResponse({"error": error}, status_code=400)
            try:
                result = _pack_and_serve(served, staging)
            except PackError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
            return JSONResponse({**result, "archive": _archive_names(served)})
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    @web.get("/api/documents")
    def documents() -> dict:
        return {"documents": _archive_names(served), "managed": served.archive is not None}

    @web.post("/api/remove")
    def remove(req: RemoveReq) -> JSONResponse:
        """Drop one uploaded document and repack from the rest."""
        name = Path(req.name).name
        archive = served.archive
        if archive is None or not archive.is_dir():
            return JSONResponse({"error": "this bundle has no uploaded documents"}, status_code=400)
        if name not in _archive_names(served):
            return JSONResponse({"error": f"{req.name} is not in the archive"}, status_code=404)
        remaining = [n for n in _archive_names(served) if n != name]
        if not remaining:
            return JSONResponse({"error": "that is the last document. Use Start over instead."}, status_code=400)
        staging = Path(tempfile.mkdtemp(prefix="claimhawk-upload-"))
        try:
            for other in remaining:
                shutil.copy2(archive / other, staging / other)
            try:
                result = _pack_and_serve(served, staging)
            except PackError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
            return JSONResponse({**result, "archive": _archive_names(served)})
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    @web.post("/api/reset")
    def reset() -> dict:
        """Forget the uploaded sources, so the next upload starts a fresh archive."""
        if served.archive is not None:
            shutil.rmtree(served.archive, ignore_errors=True)
        return {"documents": [], "managed": served.archive is not None}

    @web.post("/api/compare")
    def compare(req: CompareReq) -> dict:
        rag_hits = served.rag.search(req.question, k=4)
        if not os.environ.get("SUBQ_API_KEY"):
            return {
                "rag_chunks": rag_hits,
                "savant_answer": "SUBQ_API_KEY not set. Export SUBQ_API_KEY to stream live SubQ Savant 1.4 audits.",
                "telemetry": SubqTelemetry().to_dict(),
            }
        try:
            ans, telem = query_savant(served.bundle.payload, req.question, stream_to_stdout=False)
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
    uvicorn.run(make_web_app(loaded, port, bundle), host="127.0.0.1", port=port, log_level="warning")


def _print_telemetry(t: SubqTelemetry) -> None:
    hit_pct = (t.cached_tokens / t.prompt_tokens * 100.0) if t.prompt_tokens else 0.0
    typer.echo(
        f"\n\033[36m[Telemetry] Prompt: {t.prompt_tokens:,} tok | Cached: {t.cached_tokens:,} tok ({hit_pct:.1f}%) "
        f"| Output: {t.completion_tokens:,} tok | TTFT: {t.ttft_ms/1000:.1f}s | Total: {t.total_duration_ms/1000:.1f}s "
        f"| Est. Cost: ${t.estimated_cost_usd:.4f}\033[0m"
    )

