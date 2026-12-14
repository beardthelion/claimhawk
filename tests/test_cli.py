import json
import shutil
import stat
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

import claimhawk.cli as cli
from claimhawk.packer import HawkBundle, build_hawk_bundle
from claimhawk.subq_client import SubqError, SubqTelemetry

runner = CliRunner()
PORT = 9999
LOCAL = {"host": f"127.0.0.1:{PORT}"}


@pytest.fixture(scope="module")
def demo_dir(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("cli")
    result = runner.invoke(cli.app, ["demo", "--out-dir", str(d / "a"), "--bundle-out", str(d / "b.hawk")])
    assert result.exit_code == 0, result.output
    return d


def test_demo_writes_owner_only_bundle(demo_dir: Path) -> None:
    bundle = demo_dir / "b.hawk"
    assert stat.S_IMODE(bundle.stat().st_mode) == 0o600
    assert HawkBundle.load(bundle).stats.documents == 4


def test_missing_bundle_is_a_clean_error(tmp_path: Path) -> None:
    for cmd in (["audit"], ["ask", "q"], ["bench"]):
        r = runner.invoke(cli.app, [*cmd, "--bundle", str(tmp_path / "none.hawk")])
        assert r.exit_code == 1 and "bundle not found" in r.output
        assert "Traceback" not in r.output


def test_pack_of_empty_dir_fails_and_writes_nothing(tmp_path: Path) -> None:
    r = runner.invoke(cli.app, ["pack", str(tmp_path), "--out", str(tmp_path / "o.hawk")])
    assert r.exit_code == 1 and "nothing to pack" in r.output
    assert not (tmp_path / "o.hawk").exists()


def test_pack_reports_skipped_files(tmp_path: Path) -> None:
    (tmp_path / "eob_ok.txt").write_text("fine")
    (tmp_path / "eob_big.txt").write_text("x" * 40_000)
    r = runner.invoke(cli.app, ["pack", str(tmp_path), "--max-tokens", "500", "--out", str(tmp_path / "o.hawk")])
    assert r.exit_code == 0
    assert "skipped: eob_big.txt" in r.output


def test_audit_feeds_findings_into_the_appeal_pass(demo_dir: Path, monkeypatch) -> None:
    prompts: list[str] = []

    def fake(payload: str, question: str, stream_to_stdout: bool = False, transport=None):
        prompts.append(question)
        return ("FINDINGS: EOB-2026-0412 $680" if len(prompts) == 1 else "LETTERS"), SubqTelemetry()

    monkeypatch.setattr(cli, "query_savant", fake)
    r = runner.invoke(cli.app, ["audit", "--bundle", str(demo_dir / "b.hawk")])
    assert r.exit_code == 0, r.output
    assert len(prompts) == 2
    assert "FINDINGS: EOB-2026-0412 $680" in prompts[1]


def test_audit_stops_on_subq_error(demo_dir: Path, monkeypatch) -> None:
    def boom(*a, **k):
        raise SubqError("SubQ API error (401): bad key")

    monkeypatch.setattr(cli, "query_savant", boom)
    r = runner.invoke(cli.app, ["audit", "--bundle", str(demo_dir / "b.hawk")])
    assert r.exit_code == 1 and "401" in r.output and "Traceback" not in r.output


def test_bench_offline_and_live(demo_dir: Path, monkeypatch, tmp_path: Path) -> None:
    out = tmp_path / "r.json"
    r = runner.invoke(cli.app, ["bench", "--bundle", str(demo_dir / "b.hawk"), "--out", str(out)])
    assert r.exit_code == 0 and "RAG top-4" in r.output and "Savant" not in r.output
    answer = "EOB-2026-0412 is wrong: $680 [EOB_Ledger_2026.pdf:p2] [SPD_2026_Family_Gold.pdf:p48]"
    monkeypatch.setattr(cli, "query_savant", lambda *a, **k: (answer, SubqTelemetry()))
    r = runner.invoke(cli.app, ["bench", "--bundle", str(demo_dir / "b.hawk"), "--live", "--out", str(out)])
    assert r.exit_code == 0 and "found 1/4" in r.output
    assert json.loads(out.read_text())["savant"]["score"]["found"] == 1


def test_bench_rejects_a_non_demo_bundle(tmp_path: Path) -> None:
    (tmp_path / "eob.txt").write_text("x")
    build_hawk_bundle(tmp_path).save(tmp_path / "b.hawk")
    r = runner.invoke(cli.app, ["bench", "--bundle", str(tmp_path / "b.hawk")])
    assert r.exit_code == 1 and "claimhawk demo" in r.output


@pytest.fixture
def client(demo_dir: Path) -> TestClient:
    return TestClient(cli.make_web_app(HawkBundle.load(demo_dir / "b.hawk"), PORT), base_url=f"http://127.0.0.1:{PORT}")


def test_dashboard_serves_stats_on_loopback_host(client: TestClient) -> None:
    assert client.get("/api/stats", headers=LOCAL).json()["total_tokens"] > 0
    assert "ClaimHawk" in client.get("/", headers=LOCAL).text


def test_dashboard_rejects_rebound_host_and_foreign_origin(client: TestClient, monkeypatch) -> None:
    calls = []
    monkeypatch.setattr(cli, "query_savant", lambda *a, **k: calls.append(1) or ("x", SubqTelemetry()))
    monkeypatch.setenv("SUBQ_API_KEY", "k")
    assert client.get("/api/stats", headers={"host": "evil.example:9999"}).status_code == 403
    r = client.post("/api/compare", json={"question": "q"}, headers={**LOCAL, "origin": "http://evil.example"})
    assert r.status_code == 403 and calls == []
    ok = client.post("/api/compare", json={"question": "q"}, headers={**LOCAL, "origin": f"http://127.0.0.1:{PORT}"})
    assert ok.status_code == 200 and calls == [1]


def test_compare_without_key_and_on_failure(client: TestClient, monkeypatch) -> None:
    monkeypatch.delenv("SUBQ_API_KEY", raising=False)
    body = client.post("/api/compare", json={"question": "balance billed anesthesia"}, headers=LOCAL).json()
    assert "SUBQ_API_KEY not set" in body["savant_answer"] and body["rag_chunks"]
    monkeypatch.setenv("SUBQ_API_KEY", "k")

    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(cli, "query_savant", boom)
    r = client.post("/api/compare", json={"question": "balance billed anesthesia"}, headers=LOCAL)
    assert r.status_code == 200 and "Savant call failed" in r.json()["savant_answer"]


def test_upload_packs_documents_into_the_served_bundle(client: TestClient) -> None:
    files = [
        ("files", ("spd_2027.txt", b"Plan year 2027: deductible $1,200.\n", "text/plain")),
        ("files", ("eob_2027_q1.txt", b"EOB: billed $840, plan paid $0.\n", "text/plain")),
    ]
    r = client.post("/api/upload", files=files, headers=LOCAL)
    assert r.status_code == 200, r.text
    assert r.json()["documents"] == 2
    # The dashboard now serves what was uploaded, not the bundle it started with.
    assert client.get("/api/stats", headers=LOCAL).json()["documents"] == 2


def test_upload_rejects_other_types_and_keeps_the_bundle(client: TestClient) -> None:
    before = client.get("/api/stats", headers=LOCAL).json()["total_tokens"]
    r = client.post("/api/upload", files=[("files", ("evil.exe", b"MZ", "application/octet-stream"))], headers=LOCAL)
    assert r.status_code == 400 and "evil.exe: only .md, .pdf, .txt files are packed" in r.json()["error"]
    assert client.get("/api/stats", headers=LOCAL).json()["total_tokens"] == before


def test_upload_keeps_only_the_last_path_component(client: TestClient) -> None:
    probe = "claimhawk-escape-probe.txt"
    r = client.post("/api/upload", files=[("files", (f"../../{probe}", b"hello", "text/plain"))], headers=LOCAL)
    assert r.status_code == 200, r.text
    assert not Path("/tmp", probe).exists()
    assert not Path(probe).exists()


def test_upload_saves_the_bundle_when_the_app_has_a_path(demo_dir: Path, tmp_path: Path) -> None:
    own = tmp_path / "own.hawk"
    shutil.copy(demo_dir / "b.hawk", own)
    c = TestClient(cli.make_web_app(HawkBundle.load(own), PORT, own), base_url=f"http://127.0.0.1:{PORT}")
    r = c.post("/api/upload", files=[("files", ("note.txt", b"Visit note: follow-up in two weeks.", "text/plain"))], headers=LOCAL)
    assert r.status_code == 200, r.text
    assert HawkBundle.load(own).stats.documents == 1


def test_second_upload_adds_to_the_first(demo_dir: Path, tmp_path: Path) -> None:
    own = tmp_path / "again.hawk"
    shutil.copy(demo_dir / "b.hawk", own)
    c = TestClient(cli.make_web_app(HawkBundle.load(own), PORT, own), base_url=f"http://127.0.0.1:{PORT}")
    first = c.post("/api/upload", files=[("files", ("spd.txt", b"deductible $1,200", "text/plain"))], headers=LOCAL)
    assert first.json()["documents"] == 1
    # Same name on purpose: the second copy must not overwrite the first.
    second = c.post("/api/upload", files=[("files", ("spd.txt", b"oop max $4,000", "text/plain"))], headers=LOCAL)
    assert second.status_code == 200, second.text
    assert second.json()["documents"] == 2
    assert "deductible $1,200" in HawkBundle.load(own).payload


def test_remove_repacks_the_rest_and_reset_clears_the_archive(demo_dir: Path, tmp_path: Path) -> None:
    own = tmp_path / "manage.hawk"
    shutil.copy(demo_dir / "b.hawk", own)
    c = TestClient(cli.make_web_app(HawkBundle.load(own), PORT, own), base_url=f"http://127.0.0.1:{PORT}")
    files = [("files", ("a.txt", b"deductible $1,200", "text/plain")), ("files", ("b.txt", b"oop max $4,000", "text/plain"))]
    assert c.post("/api/upload", files=files, headers=LOCAL).json()["documents"] == 2
    assert c.get("/api/documents", headers=LOCAL).json()["documents"] == ["a.txt", "b.txt"]

    gone = c.post("/api/remove", json={"name": "../a.txt"}, headers=LOCAL)  # sanitized to a.txt
    assert gone.status_code == 200, gone.text and gone.json()
    assert gone.json()["documents"] == 1
    assert "deductible $1,200" not in HawkBundle.load(own).payload

    last = c.post("/api/remove", json={"name": "b.txt"}, headers=LOCAL)
    assert last.status_code == 400 and "Start over" in last.json()["error"]

    assert c.post("/api/reset", headers=LOCAL).json()["documents"] == []
    assert c.get("/api/documents", headers=LOCAL).json()["documents"] == []



