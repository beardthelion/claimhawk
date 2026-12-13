import json

import httpx
import pytest

from claimhawk.subq_client import SubqError, SubqTelemetry, query_savant


def _sse(*events: object, done: bool = True) -> bytes:
    lines = [f"data: {e if isinstance(e, str) else json.dumps(e)}\n" for e in events]
    if done:
        lines.append("data: [DONE]\n")
    return "\n".join(lines).encode()


def _transport(body: bytes, status: int = 200, seen: list | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, content=body, headers={"content-type": "text/event-stream"})

    return httpx.MockTransport(handler)


def _chunk(content: str | None = None, **delta: str) -> dict:
    d = dict(delta)
    if content is not None:
        d["content"] = content
    return {"choices": [{"delta": d}]}


USAGE = {"usage": {"prompt_tokens": 1_000_000, "completion_tokens": 200, "prompt_tokens_details": {"cached_tokens": 600_000}}}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SUBQ_API_KEY", "test-key")
    monkeypatch.delenv("SUBQ_BASE_URL", raising=False)


def test_streams_answer_usage_and_cost() -> None:
    seen: list[httpx.Request] = []
    body = _sse(_chunk("Hello "), _chunk("world"), USAGE)
    answer, t = query_savant("BUNDLE", "Q?", transport=_transport(body, seen=seen))
    assert answer == "Hello world"
    assert (t.prompt_tokens, t.cached_tokens, t.completion_tokens) == (1_000_000, 600_000, 200)
    assert t.estimated_cost_usd == pytest.approx((400_000 * 0.10 + 600_000 * 0.01 + 200 * 0.50) / 1e6)
    sent = json.loads(seen[0].content)
    assert sent["messages"][1]["content"].startswith("BUNDLE")
    assert sent["messages"][1]["content"].endswith("</forensic_audit_query>")
    assert seen[0].headers["authorization"] == "Bearer test-key"


def test_http_error_is_raised_with_status() -> None:
    with pytest.raises(SubqError, match="401"):
        query_savant("B", "Q", transport=_transport(b'{"error":"bad key"}', status=401))


def test_429_is_retried_honouring_retry_after(monkeypatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("claimhawk.subq_client.time.sleep", lambda s: sleeps.append(s))
    calls = {"n": 0}
    body = _sse(_chunk("ok"), USAGE)

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(
                429, content=b'{"error":{"message":"rate limited"}}', headers={"retry-after": "7"}
            )
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    answer, _ = query_savant("B", "Q", transport=httpx.MockTransport(handler))
    assert answer == "ok"
    assert calls["n"] == 2
    assert sleeps == [7.0]


def test_429_is_raised_after_the_last_attempt(monkeypatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("claimhawk.subq_client.time.sleep", lambda s: sleeps.append(s))
    with pytest.raises(SubqError, match="429"):
        query_savant("B", "Q", transport=_transport(b"rate limited", status=429))
    assert len(sleeps) == 2


def test_in_stream_error_object_is_raised() -> None:
    body = _sse(_chunk("partial"), {"error": {"message": "context too long"}})
    with pytest.raises(SubqError, match="context too long"):
        query_savant("B", "Q", transport=_transport(body))


def test_empty_answer_is_an_error() -> None:
    body = _sse({"choices": [{"delta": {}, "finish_reason": "stop"}]}, USAGE)
    with pytest.raises(SubqError, match="no answer"):
        query_savant("B", "Q", transport=_transport(body))


def test_missing_usage_warns_instead_of_reporting_zero_silently(capsys) -> None:
    _, t = query_savant("B", "Q", transport=_transport(_sse(_chunk("ok"))))
    assert t.prompt_tokens == 0
    assert "no usage block" in capsys.readouterr().err


def test_truncated_stream_warns(capsys) -> None:
    query_savant("B", "Q", transport=_transport(_sse(_chunk("ok"), USAGE, done=False)))
    assert "without [DONE]" in capsys.readouterr().err


def test_length_finish_warns(capsys) -> None:
    body = _sse({"choices": [{"delta": {"content": "cut"}, "finish_reason": "length"}]}, USAGE)
    query_savant("B", "Q", transport=_transport(body))
    assert "cut off" in capsys.readouterr().err


def test_opaque_reasoning_is_not_printed(capsys) -> None:
    body = _sse(_chunk(reasoning="gAAAAAB-encrypted-blob"), _chunk("answer"), USAGE)
    _, t = query_savant("B", "Q", stream_to_stdout=True, transport=_transport(body))
    out = capsys.readouterr().out
    assert "encrypted-blob" not in out and "answer" in out
    assert t.ttft_ms >= 0


def test_missing_key_and_plain_http_base_are_refused(monkeypatch) -> None:
    monkeypatch.setenv("SUBQ_BASE_URL", "http://example.com/v1")
    with pytest.raises(SubqError, match="https"):
        query_savant("B", "Q", transport=_transport(b""))
    monkeypatch.delenv("SUBQ_API_KEY")
    with pytest.raises(SubqError, match="not set"):
        query_savant("B", "Q", transport=_transport(b""))


def test_localhost_http_is_allowed(monkeypatch) -> None:
    monkeypatch.setenv("SUBQ_BASE_URL", "http://127.0.0.1:9/v1")
    answer, _ = query_savant("B", "Q", transport=_transport(_sse(_chunk("ok"), USAGE)))
    assert answer == "ok"


def test_telemetry_dict_round_trip() -> None:
    assert SubqTelemetry().to_dict()["estimated_cost_usd"] == 0.0
