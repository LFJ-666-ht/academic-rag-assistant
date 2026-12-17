"""推理档位：规则判档、payload 映射，以及档位透传到生成器。"""

import pytest
from helpers import pdf

from backend.generation import (
    DEPTH_PRESETS,
    SYSTEM,
    DeepSeek,
    GenerationError,
    pick_depth,
    stream_question,
)

ARK = "https://ark.cn-beijing.volces.com/api/v3"
MODEL = "deepseek-v4-1-flash-261017"


def configure(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
    monkeypatch.setenv("DEEPSEEK_MODEL", MODEL)
    monkeypatch.setenv("DEEPSEEK_BASE_URL", ARK)
    # 断言的是档位上限本身，不能被本地 .env 里的输出预算截断
    monkeypatch.setenv("DEEPSEEK_MAX_TOKENS", "393216")


def test_pick_depth_rules():
    assert pick_depth("这篇论文用了什么数据集") == "fast"
    assert pick_depth("比较这两篇论文在方法上的差异") == "deep"
    assert pick_depth("detector", scope_count=2) == "deep"
    assert (
        pick_depth("请分析该方法在高温下的稳定性以及可能的改进方向，并简要说明判断依据")
        == "balanced"
    )


def test_every_tier_has_a_preset():
    assert set(DEPTH_PRESETS) == {"fast", "balanced", "deep"}


def test_request_maps_depth_to_payload(monkeypatch):
    configure(monkeypatch)
    generator = DeepSeek()
    _, _, fast, _, _, _ = generator._request(SYSTEM, {"q": 1}, False, depth="fast")
    assert fast["thinking"] == {"type": "disabled"}
    assert fast["reasoning_effort"] == "none"
    assert fast["max_tokens"] == 4096

    _, _, balanced, _, _, _ = generator._request(SYSTEM, {"q": 1}, False, depth="balanced")
    assert balanced["thinking"] == {"type": "enabled"}
    assert balanced["reasoning_effort"] == "medium"
    assert balanced["max_tokens"] == 16384

    _, _, deep, _, _, _ = generator._request(SYSTEM, {"q": 1}, False, depth="deep")
    assert deep["thinking"] == {"type": "enabled"}
    assert deep["reasoning_effort"] == "max"
    assert deep["max_tokens"] == 32768


def test_auto_depth_keeps_global_default(monkeypatch):
    configure(monkeypatch)
    _, _, payload, _, _, _ = DeepSeek()._request(SYSTEM, {"q": 1}, False, depth="auto")
    # auto 不注入档位，沿用环境变量推导出的 max
    assert payload["reasoning_effort"] == "max"
    assert payload["thinking"] == {"type": "enabled"}


def test_invalid_depth_is_rejected(monkeypatch):
    configure(monkeypatch)
    with pytest.raises(GenerationError):
        DeepSeek()._request(SYSTEM, {"q": 1}, False, depth="ultra")


def test_translation_ignores_depth(monkeypatch):
    configure(monkeypatch)
    _, _, payload, _, _, _ = DeepSeek()._request(
        SYSTEM, {"q": 1}, False, translation=True, depth="deep"
    )
    # 翻译任务固定关机推理，不受档位影响
    assert payload["thinking"] == {"type": "disabled"}
    assert payload["reasoning_effort"] == "none"


def test_stream_question_passes_tier_to_generator(kb):
    class Recorder:
        def __init__(self):
            self.depths = []

        def stream(self, question, evidence, depth="auto"):
            self.depths.append(depth)
            yield {"type": "result", "text": "答案是 [1]"}

    kb.ingest("alice", "paper.pdf", pdf())
    recorder = Recorder()
    events = list(stream_question(kb, recorder, "alice", "detector", depth="fast"))

    assert recorder.depths == ["fast"]
    messages = [e.get("message", "") for e in events if e["type"] == "progress"]
    assert any("快速" in message for message in messages)
    assert any(event["type"] == "done" for event in events)


def test_stream_question_resolves_auto_for_cross_paper(kb):
    class Recorder:
        def __init__(self):
            self.depths = []

        def stream(self, question, evidence, depth="auto"):
            self.depths.append(depth)
            yield {"type": "result", "text": "答案 [1]"}

    first = kb.ingest("alice", "one.pdf", pdf())
    second = kb.ingest("alice", "two.pdf", pdf("Another paper about detectors."))
    recorder = Recorder()
    list(
        stream_question(
            kb,
            recorder,
            "alice",
            "detector",
            document_ids=[first["document_id"], second["document_id"]],
        )
    )
    assert recorder.depths == ["deep"]
