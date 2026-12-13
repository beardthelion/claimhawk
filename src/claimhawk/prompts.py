from __future__ import annotations

AUDIT_PROMPT = (
    "Audit every EOB and itemized bill in <layer_eobs> and <layer_itemized_bills> against all plan rules "
    "in <layer_plan_rules> and clinical notes in <layer_clinical_notes>. Identify every wrongful denial, "
    "duplicate facility fee, balance-billing violation, and out-of-pocket maximum miscalculation. "
    "For each finding, cite exact `[filename.pdf:pN]` anchors and compute the exact recoverable dollar total."
)

APPEAL_PROMPT = (
    "Draft formal, ready-to-send insurance appeal and billing dispute letters for every recoverable error "
    "listed in the findings below, citing exact claim IDs, dates of service, CPT/Revenue codes, and SPD page numbers."
)

DASHBOARD_QUESTION = (
    "Find every wrongful denial, duplicate facility charge, balance bill, and OOP max error across our entire "
    "2026 archive, cite exact PDF pages, and total the recoverable dollars."
)


def appeal_prompt(findings: str) -> str:
    """Each SubQ call is stateless, so the appeal pass has to carry the audit findings itself."""
    return f"{APPEAL_PROMPT}\n\n<findings>\n{findings}\n</findings>"
