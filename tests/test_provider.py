"""非 Ark 服务商：不发 Ark 专有字段，并按需透传额外参数。"""

import pytest

from backend.generation import SYSTEM, DeepSeek, GenerationError

BAILIAN = "https://ws-1q3ftb81ir4yvlqu.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"


def configure(monkeypatch, base=BAILIAN, model="qwen-plus"):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setenv("DEEPSEEK_MODEL", model)
    monkeypatch.setenv("DEEPSEEK_BASE_URL", base)
    monkeypatch.delenv("DEEPSEEK_EXTRA_BODY", raising=False)
    monkeypatch.delenv("DEEPSEEK_THINKING_PARAMS", raising=False)


def test_openai_compatible_drops_ark_fields(monkeypatch):
    configure(monkeypatch)
    # 即使环境里写了 Ark 的档位，也不能发给百炼这类兼容服务，否则 400
    monkeypatch.setenv("DEEPSEEK_THINKING", "enabled")
    monkeypatch.setenv("DEEPSEEK_REASONING_EFFORT", "max")
    _, _, payload, _, _, _ = DeepSeek()._request(SYSTEM, {"q": 1}, False, depth="deep")
    assert "thinking" not in payload
    assert "reasoning_effort" not in payload
    assert payload["model"] == "qwen-plus"


def test_opt_in_sends_reasoning_effort(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("DEEPSEEK_THINKING_PARAMS", "openai")
    monkeypatch.setenv("DEEPSEEK_REASONING_EFFORT", "medium")
    monkeypatch.setenv("DEEPSEEK_THINKING", "auto")
    _, _, payload, _, _, _ = DeepSeek()._request(SYSTEM, {"q": 1}, False)
    assert payload["reasoning_effort"] == "medium"


def test_extra_body_is_merged(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("DEEPSEEK_EXTRA_BODY", '{"enable_thinking": false, "top_p": 0.8}')
    _, _, payload, _, _, _ = DeepSeek()._request(SYSTEM, {"q": 1}, False)
    assert payload["enable_thinking"] is False
    assert payload["top_p"] == 0.8
    assert payload["model"] == "qwen-plus"


def test_invalid_extra_body_is_rejected(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("DEEPSEEK_EXTRA_BODY", "{oops}")
    with pytest.raises(GenerationError):
        DeepSeek()._request(SYSTEM, {"q": 1}, False)


def test_extra_body_must_be_object(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setenv("DEEPSEEK_EXTRA_BODY", "[1, 2]")
    with pytest.raises(GenerationError):
        DeepSeek()._request(SYSTEM, {"q": 1}, False)


def test_ark_still_sends_thinking(monkeypatch):
    configure(
        monkeypatch,
        base="https://ark.cn-beijing.volces.com/api/v3",
        model="deepseek-v4-1-flash-261017",
    )
    _, _, payload, _, _, _ = DeepSeek()._request(SYSTEM, {"q": 1}, False, depth="fast")
    assert payload["thinking"] == {"type": "disabled"}
    assert payload["reasoning_effort"] == "none"
