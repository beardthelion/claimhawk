from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from urllib.parse import urlparse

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


class SubqError(RuntimeError):
    """The SubQ call failed or returned nothing usable."""


def _check_base_url(base_url: str) -> None:
    """The bearer token and the whole archive go to this URL, so refuse plain http off localhost."""
    parsed = urlparse(base_url)
    local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        raise SubqError(f"SUBQ_BASE_URL must be https (got {base_url!r})")


def _warn(msg: str) -> None:
    print(f"warning: {msg}", file=sys.stderr, flush=True)


_MAX_ATTEMPTS = 3


def _retryable(status: int) -> bool:
    return status == 429 or status >= 500


def _retry_delay(resp: httpx.Response, attempt: int) -> float:
    """Honour Retry-After when the API sends it, else back off a minute per attempt.

    A 429 here is the per-minute input-token limit, so a short delay would just fail again.
    """
    header = resp.headers.get("retry-after")
    if header:
        try:
            return min(300.0, max(1.0, float(header)))
        except ValueError:
            pass
    return 60.0 * attempt


def query_savant(
    bundle_payload: str,
    question: str,
    stream_to_stdout: bool = False,
    transport: httpx.BaseTransport | None = None,
) -> tuple[str, SubqTelemetry]:
    api_key = os.environ.get("SUBQ_API_KEY")
    if not api_key:
        raise SubqError("SUBQ_API_KEY environment variable is not set.")

    base_url = os.environ.get("SUBQ_BASE_URL", "https://api.subq.ai/v1").rstrip("/")
    _check_base_url(base_url)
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
    finish_reason: str | None = None
    saw_usage = False
    saw_done = False

    timeout = httpx.Timeout(600.0, connect=30.0)
    with httpx.Client(timeout=timeout, transport=transport) as client:
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            with client.stream(
                "POST",
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json=body,
            ) as resp:
                if resp.status_code >= 400:
                    detail = resp.read().decode("utf-8", errors="replace")
                    if _retryable(resp.status_code) and attempt < _MAX_ATTEMPTS:
                        delay = _retry_delay(resp, attempt)
                        _warn(
                            f"SubQ API error ({resp.status_code}), retrying in {delay:.0f}s "
                            f"(attempt {attempt} of {_MAX_ATTEMPTS}): {detail[:200]}"
                        )
                        time.sleep(delay)
                        continue
                    raise SubqError(f"SubQ API error ({resp.status_code}): {detail[:500]}")

                for line in resp.iter_lines():
                    if not line or not line.startswith("data: "):
                        continue
                    data = line[6:].strip()
                    if data == "[DONE]":
                        saw_done = True
                        break
                    try:
                        parsed = json.loads(data)
                    except json.JSONDecodeError:
                        continue

                    if parsed.get("error"):
                        raise SubqError(f"SubQ stream error: {json.dumps(parsed['error'])[:500]}")

                    usage = parsed.get("usage")
                    if usage:
                        saw_usage = True
                        telemetry.prompt_tokens = usage.get("prompt_tokens", 0) or 0
                        telemetry.completion_tokens = usage.get("completion_tokens", 0) or 0
                        details = usage.get("prompt_tokens_details") or {}
                        telemetry.cached_tokens = details.get("cached_tokens", 0) or 0

                    for choice in parsed.get("choices") or []:
                        finish_reason = choice.get("finish_reason") or finish_reason
                        delta = choice.get("delta") or {}
                        reasoning = delta.get("reasoning_content")
                        if delta.get("reasoning") and not first_token:
                            # Savant sends this field as an opaque blob: count it for TTFT, never print it.
                            telemetry.ttft_ms = int((time.perf_counter() - start) * 1000)
                            first_token = True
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
                break

    if stream_to_stdout:
        if in_thinking:
            print("\033[0m", end="")
        print()

    telemetry.total_duration_ms = int((time.perf_counter() - start) * 1000)
    telemetry.finalize()
    answer = "".join(answer_parts)
    if not answer.strip():
        raise SubqError(f"SubQ returned no answer text (finish_reason={finish_reason!r})")
    if finish_reason == "length":
        _warn("answer was cut off at the output limit")
    if not saw_usage:
        _warn("SubQ sent no usage block, so token counts and cost below are zero, not measured")
    elif not saw_done:
        _warn("stream ended without [DONE]; the answer may be incomplete")
    return answer, telemetry