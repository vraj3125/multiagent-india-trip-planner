import json

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.api.main import create_app
from app.config import Mode, Settings
from app.llm import FakeLLM, build_llm
from app.tracing import LocalTracer, build_tracer
from app.tracing.langfuse_stub import LangfuseTracer


def no_key_settings(tmp_path, **kw) -> Settings:
    return Settings(_env_file=None, trace_dir=str(tmp_path), **kw)


def test_health_with_no_keys(tmp_path):
    with TestClient(create_app(no_key_settings(tmp_path, database_url="sqlite+aiosqlite:///:memory:"))) as client:
        r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert (body["status"], body["llm"], body["tracer"]) == ("ok", "FakeLLM", "LocalTracer")
    assert body["integrations"]["routing"] == "mock" and body["integrations"]["trains"] == "mock"


def test_real_llm_without_key_falls_back_to_fake(tmp_path, caplog):
    s = no_key_settings(tmp_path, llm_mode=Mode.REAL)
    assert isinstance(build_llm(s), FakeLLM)
    assert "falling back" in caplog.text


def test_real_llm_without_model_falls_back_to_fake(tmp_path):
    s = no_key_settings(tmp_path, llm_mode=Mode.REAL, gemini_api_key="k")
    assert isinstance(build_llm(s), FakeLLM)


def test_effective_mode_keeps_mock(tmp_path):
    s = no_key_settings(tmp_path)
    assert s.effective_mode(Mode.MOCK, "", "routing") is Mode.MOCK
    assert s.effective_mode(Mode.REAL, "", "routing") is Mode.MOCK


async def test_fake_llm_is_deterministic():
    llm = FakeLLM()
    a = await llm.generate("hello")
    b = await llm.generate("hello")
    assert a.text == b.text and a.usage.input_tokens == 1


async def test_fake_llm_structured():
    class Out(BaseModel):
        n: int = 7

    llm = FakeLLM()
    obj, usage = await llm.generate_structured("x", Out)
    assert obj.n == 7 and usage.output_tokens > 0
    llm.register(Out, lambda p: Out(n=len(p)))
    obj, _ = await llm.generate_structured("abcd", Out)
    assert obj.n == 4


def test_local_tracer_writes_jsonl(tmp_path):
    tracer = LocalTracer(tmp_path, usd_per_1k_in=1.0, usd_per_1k_out=2.0)
    with tracer.span("supervisor", "agent", session_id="s1", step=1) as sp:
        sp.tokens_in, sp.tokens_out = 1000, 500
    files = list(tmp_path.glob("spans-*.jsonl"))
    assert len(files) == 1
    row = json.loads(files[0].read_text(encoding="utf-8").strip())
    assert row["name"] == "supervisor" and row["kind"] == "agent"
    assert row["estimated_cost_usd"] == 2.0 and row["attrs"] == {"step": 1}
    assert row["latency_ms"] >= 0 and row["error"] is None


def test_tracer_records_error_and_reraises(tmp_path):
    tracer = LocalTracer(tmp_path)
    with pytest.raises(ValueError):
        with tracer.span("tool", "tool"):
            raise ValueError("boom")
    row = json.loads(next(tmp_path.glob("spans-*.jsonl")).read_text(encoding="utf-8"))
    assert row["error"] == "ValueError"


def test_build_tracer_local_and_unknown(tmp_path):
    assert isinstance(build_tracer(no_key_settings(tmp_path)), LocalTracer)
    with pytest.raises(ValueError):
        build_tracer(no_key_settings(tmp_path, tracer="langfuse"))


def test_langfuse_stub_fails_loudly():
    with pytest.raises(NotImplementedError):
        LangfuseTracer()
