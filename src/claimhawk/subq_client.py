from __future__ import annotations

import json
import os
import time
from dataclasses import asdict, dataclass
from typing import Iterator
import httpx

SYSTEM_PROMPT = (
    "You are ClaimHawk, a zero-RAG forensic medical billing and insurance policy auditor powered by SubQ Savant 1.4. "
    "You hold the household's entire multi-year Summary Plan Description (SPD), riders, Explanation of Benefits (EOBs), "
    "itemized provider bills, and clinical visit notes simultaneously in context. "
    "Every finding MUST cite exact anchors in `[filename.pdf:pN]` format, compute exact dollar discrepancies, "
    "and quote the controlling policy clause."
)


@dataclass
class SubqTelemetry:
    prompt_tokens: int = 0
    cached_tokens: int = 0
    completion_tokens: int = 0
    ttft_ms: int = 0
    total_duration_ms: int = 0
    estimated_cost_usd: float = 0.0

    def finalize(self) -> None:
        uncached = max(0, self.prompt_tokens - self.cached_tokens)
        self.estimated_cost_usd = (
            uncached * 0.10 + self.cached_tokens * 0.01 + self.completion_tokens * 0.50
        ) / 1_000_000.0

    def to_dict(self) -> dict:
        return asdict(self)


def query_savant(
    bundle_payload: str,
    question: str,
    stream_to_stdout: bool = False,
) -> tuple[str, SubqTelemetry]:
    api_key = os.environ.get("SUBQ_API_KEY")
    if not api_key:
        raise RuntimeError("SUBQ_API_KEY environment variable is not set.")

    base_url = os.environ.get("SUBQ_BASE_URL", "https://api.subq.ai/v1").rstrip("/")
    model = os.environ.get("SUBQ_MODEL", "subq-savant-1.4")

    # Keep the entire multi-year PDF archive strictly at the prefix for 100% cache hits.
    user_prompt = f"{bundle_payload}\n\n<forensic_audit_query>\n{question}\n</forensic_audit_query>"

    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        "stream": True,
        "stream_options": {"include_usage": True},
    }

    telemetry = SubqTelemetry()
    start = time.perf_counter()
    first_token = False
    in_thinking = False
    answer_parts: list[str] = []

    with httpx.Client(timeout=600.0) as client:
        with client.stream(
            "POST",
            f"{base_url}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json=body,
        ) as resp:
            if resp.status_code >= 400:
                detail = resp.read().decode("utf-8", errors="replace")
                raise RuntimeError(f"SubQ API error ({resp.status_code}): {detail}")

            for line in resp.iter_lines():
                if not line or not line.startswith("data: "):
                    continue
                data = line[6:].strip()
                if data == "[DONE]":
                    break
                try:
                    parsed = json.loads(data)
                except json.JSONDecodeError:
                    continue

                usage = parsed.get("usage")
                if usage:
                    telemetry.prompt_tokens = usage.get("prompt_tokens", 0) or 0
                    telemetry.completion_tokens = usage.get("completion_tokens", 0) or 0
                    details = usage.get("prompt_tokens_details") or {}
                    telemetry.cached_tokens = details.get("cached_tokens", 0) or 0

                for choice in parsed.get("choices") or []:
                    delta = choice.get("delta") or {}
                    reasoning = delta.get("reasoning_content")
                    if reasoning:
                        if not first_token:
                            telemetry.ttft_ms = int((time.perf_counter() - start) * 1000)
                            first_token = True
                        if stream_to_stdout:
                            if not in_thinking:
                                print("\033[90m[thinking] ", end="", flush=True)
                                in_thinking = True
                            print(reasoning, end="", flush=True)

                    content = delta.get("content")
                    if content:
                        if not first_token:
                            telemetry.ttft_ms = int((time.perf_counter() - start) * 1000)
                            first_token = True
                        if stream_to_stdout:
                            if in_thinking:
                                print("\033[0m\n", flush=True)
                                in_thinking = False
                            print(content, end="", flush=True)
                        answer_parts.append(content)

    if stream_to_stdout:
        if in_thinking:
            print("\033[0m", end="")
        print()

    telemetry.total_duration_ms = int((time.perf_counter() - start) * 1000)
    telemetry.finalize()
    return "".join(answer_parts), telemetry
