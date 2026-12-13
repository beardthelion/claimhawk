from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from pypdf import PdfReader


@dataclass
class LayerStats:
    plan_rules_tokens: int
    eob_tokens: int
    itemized_bills_tokens: int
    clinical_notes_tokens: int
    total_tokens: int
    prefix_sha256: str


@dataclass
class HawkBundle:
    stats: LayerStats
    payload: str

    def save(self, path: Path) -> None:
        path.write_text(
            json.dumps({"stats": asdict(self.stats), "payload": self.payload}, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def load(cls, path: Path) -> "HawkBundle":
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls(stats=LayerStats(**raw["stats"]), payload=raw["payload"])


def estimate_tokens(text: str) -> int:
    return (len(text) + 3) // 4


def extract_pdf_pages(pdf_path: Path) -> str:
    reader = PdfReader(str(pdf_path))
    parts = [f'<document name="{pdf_path.name}" total_pages="{len(reader.pages)}">']
    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        parts.append(f'<page number="{idx}" anchor="[{pdf_path.name}:p{idx}]">\n{txt}\n</page>')
    parts.append("</document>")
    return "\n".join(parts)


def classify_layer(path: Path) -> str:
    lower = str(path).lower()
    if any(k in lower for k in ("spd", "policy", "rider", "formulary", "plan", "coverage")):
        return "plan_rules"
    if any(k in lower for k in ("eob", "claim", "explanation")):
        return "eobs"
    if any(k in lower for k in ("bill", "invoice", "statement", "ub04", "cms1500", "receipt")):
        return "itemized_bills"
    return "clinical_notes"


def build_hawk_bundle(archive_dir: Path, max_tokens: int = 3_600_000) -> HawkBundle:
    layers: dict[str, list[str]] = {
        "plan_rules": ["<layer_plan_rules>"],
        "eobs": ["<layer_eobs>"],
        "itemized_bills": ["<layer_itemized_bills>"],
        "clinical_notes": ["<layer_clinical_notes>"],
    }
    used = {k: estimate_tokens(v[0]) for k, v in layers.items()}
    total_used = sum(used.values())

    files = sorted(
        p for p in archive_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".pdf", ".txt", ".md"}
    )

    for path in files:
        layer = classify_layer(path)
        if path.suffix.lower() == ".pdf":
            block = extract_pdf_pages(path)
        else:
            raw = path.read_text(encoding="utf-8", errors="replace")
            block = f'<document name="{path.name}" anchor="[{path.name}:p1]">\n{raw}\n</document>'

        tok = estimate_tokens(block)
        if total_used + tok > max_tokens:
            continue
        layers[layer].append(block)
        used[layer] += tok
        total_used += tok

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

    sha = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    stats = LayerStats(
        plan_rules_tokens=used["plan_rules"],
        eob_tokens=used["eobs"],
        itemized_bills_tokens=used["itemized_bills"],
        clinical_notes_tokens=used["clinical_notes"],
        total_tokens=estimate_tokens(payload),
        prefix_sha256=sha,
    )
    return HawkBundle(stats=stats, payload=payload)
