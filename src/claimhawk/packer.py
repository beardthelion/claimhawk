from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from pypdf import PdfReader

LAYER_KEYWORDS: list[tuple[str, frozenset[str]]] = [
    ("plan_rules", frozenset({"spd", "policy", "rider", "riders", "formulary", "plan", "coverage"})),
    ("eobs", frozenset({"eob", "eobs", "claim", "claims", "explanation"})),
    ("itemized_bills", frozenset({"bill", "bills", "invoice", "statement", "ub04", "cms1500", "receipt"})),
]
SUFFIXES = {".pdf", ".txt", ".md"}

# subq-savant-1.4 takes 3.6M tokens of context. SubQ's tokenizer is unpublished and counted
# 0.6% above o200k_base on a 4M-token bundle, and the system prompt and question ride on top,
# so the default budget leaves 5% headroom.
CONTEXT_TOKENS = 3_600_000
DEFAULT_MAX_TOKENS = int(CONTEXT_TOKENS * 0.95)


class PackError(RuntimeError):
    """The archive cannot produce a usable bundle."""


@dataclass
class LayerStats:
    plan_rules_tokens: int
    eob_tokens: int
    itemized_bills_tokens: int
    clinical_notes_tokens: int
    total_tokens: int
    prefix_sha256: str
    documents: int = 0
    skipped: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class HawkBundle:
    stats: LayerStats
    payload: str

    def save(self, path: Path) -> None:
        """Write the bundle readable by the owner only. It holds the household's claims data."""
        data = json.dumps({"stats": asdict(self.stats), "payload": self.payload}, indent=2)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
        os.chmod(path, 0o600)

    @classmethod
    def load(cls, path: Path) -> "HawkBundle":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return cls(stats=LayerStats(**raw["stats"]), payload=raw["payload"])
        except FileNotFoundError:
            raise PackError(f"bundle not found: {path} (run 'claimhawk demo' or 'claimhawk pack' first)") from None
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise PackError(f"{path} is not a valid .hawk bundle: {exc}") from None


_ENCODER = None


def _encoder():
    global _ENCODER
    if _ENCODER is None:
        import tiktoken

        _ENCODER = tiktoken.get_encoding("o200k_base")
    return _ENCODER


def estimate_tokens(text: str) -> int:
    """Count tokens with tiktoken's o200k_base.

    SubQ's tokenizer is unpublished. On a synthetic archive the old estimate called 2.8M tokens, SubQ reported
    4,074,093 prompt tokens where this counts 4,048,505 for the bundle alone (0.6% under,
    before the system prompt and question). Four characters per token was 44% under there,
    which would have let a "3.6M token" bundle exceed the model's context.
    """
    return len(_encoder().encode(text))


def extract_pdf_pages(pdf_path: Path) -> tuple[str, int]:
    """Return the anchored XML block and the number of pages with no text layer."""
    reader = PdfReader(str(pdf_path))
    if reader.is_encrypted:
        raise PackError("encrypted PDF")
    name = quoteattr(pdf_path.name)
    parts = [f"<document name={name} total_pages=\"{len(reader.pages)}\">"]
    empty = 0
    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        if not txt:
            empty += 1
        anchor = quoteattr(f"[{pdf_path.name}:p{idx}]")
        parts.append(f"<page number=\"{idx}\" anchor={anchor}>\n{escape(txt)}\n</page>")
    parts.append("</document>")
    return "\n".join(parts), empty


def classify_layer(path: Path, root: Path | None = None) -> str:
    """Pick a layer from whole words in the path below the archive root.

    Matching the absolute path let a parent folder such as "claimhawk" or
    "plans" pull every file into one layer, and substring matching sent
    "explanation" to plan_rules.
    """
    rel = path.relative_to(root) if root is not None and path.is_relative_to(root) else Path(path.name)
    words = set(re.split(r"[^a-z0-9]+", str(rel).lower()))
    for layer, keywords in LAYER_KEYWORDS:
        if words & keywords:
            return layer
    return "clinical_notes"


def build_hawk_bundle(archive_dir: Path, max_tokens: int = DEFAULT_MAX_TOKENS) -> HawkBundle:
    """Pack every readable file under archive_dir, in path order, into one bundle.

    A file that would take the running total past max_tokens is skipped and listed in
    stats.skipped; later, smaller files can still fit. A bundle whose final count still
    exceeds max_tokens is refused rather than sent.
    """
    if not archive_dir.is_dir():
        raise PackError(f"archive directory not found: {archive_dir}")
    layers: dict[str, list[str]] = {
        "plan_rules": ["<layer_plan_rules>"],
        "eobs": ["<layer_eobs>"],
        "itemized_bills": ["<layer_itemized_bills>"],
        "clinical_notes": ["<layer_clinical_notes>"],
    }
    used = {k: estimate_tokens(v[0]) for k, v in layers.items()}
    total_used = sum(used.values())
    skipped: list[str] = []
    warnings: list[str] = []
    documents = 0

    files = sorted(p for p in archive_dir.rglob("*") if p.is_file() and p.suffix.lower() in SUFFIXES)

    for path in files:
        rel = path.relative_to(archive_dir)
        layer = classify_layer(path, archive_dir)
        try:
            if path.suffix.lower() == ".pdf":
                block, empty_pages = extract_pdf_pages(path)
                if empty_pages:
                    warnings.append(f"{rel}: {empty_pages} page(s) have no text layer (scanned? OCR first)")
            else:
                raw = path.read_text(encoding="utf-8", errors="replace")
                block = (
                    f"<document name={quoteattr(path.name)} anchor={quoteattr(f'[{path.name}:p1]')}>\n"
                    f"{escape(raw)}\n</document>"
                )
        except Exception as exc:  # pypdf raises many types on damaged files
            skipped.append(f"{rel}: unreadable ({type(exc).__name__}: {exc})")
            continue

        tok = estimate_tokens(block)
        if total_used + tok > max_tokens:
            skipped.append(f"{rel}: over the {max_tokens:,} token budget (~{tok:,} tokens)")
            continue
        layers[layer].append(block)
        used[layer] += tok
        total_used += tok
        documents += 1

    if documents == 0:
        detail = "; ".join(skipped) if skipped else f"no {', '.join(sorted(SUFFIXES))} files found"
        raise PackError(f"nothing to pack from {archive_dir}: {detail}")

    layers["plan_rules"].append("</layer_plan_rules>")
    layers["eobs"].append("</layer_eobs>")
    layers["itemized_bills"].append("</layer_itemized_bills>")
    layers["clinical_notes"].append("</layer_clinical_notes>")

    payload = "\n".join(
        [
            '<claimhawk_forensic_bundle version="1.0">',
            *layers["plan_rules"],
            *layers["eobs"],
            *layers["itemized_bills"],
            *layers["clinical_notes"],
            "</claimhawk_forensic_bundle>",
        ]
    )

    total = estimate_tokens(payload)
    if total > max_tokens:
        raise PackError(f"bundle is {total:,} tokens, over the {max_tokens:,} token budget")
    sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    stats = LayerStats(
        plan_rules_tokens=used["plan_rules"],
        eob_tokens=used["eobs"],
        itemized_bills_tokens=used["itemized_bills"],
        clinical_notes_tokens=used["clinical_notes"],
        total_tokens=total,
        prefix_sha256=sha,
        documents=documents,
        skipped=skipped,
        warnings=warnings,
    )
    return HawkBundle(stats=stats, payload=payload)
