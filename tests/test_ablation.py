"""检索消融：模式校验与三种召回路径都能返回结果。"""

import pytest
from fastapi.testclient import TestClient
from helpers import pdf

from backend.main import create_app


def test_invalid_mode_is_rejected(kb):
    with pytest.raises(ValueError):
        kb.retrieve("alice", "detector", 5, None, "bm25")


def test_all_modes_return_chunks(kb):
    did = kb.ingest("alice", "paper.pdf", pdf())["document_id"]
    for mode in ("hybrid", "vector", "lexical"):
        chunks = kb.retrieve("alice", "detector", 3, [did], mode)
        assert chunks, f"{mode} 未返回片段"


def test_search_endpoint_accepts_mode(kb):
    app = create_app(kb, lambda q, e, _depth="auto": "结果 [1]", {"a" * 20: "alice"})
    with TestClient(app) as client:
        headers = {"X-API-Key": "a" * 20}
        uploaded = client.post(
            "/api/documents", headers=headers, files={"file": ("x.pdf", pdf(), "application/pdf")}
        )
        assert uploaded.status_code == 200, uploaded.text
        for mode in ("hybrid", "vector", "lexical"):
            response = client.post(
                "/api/search",
                headers=headers,
                params={"mode": mode},
                json={"question": "detector", "top_k": 3},
            )
            assert response.status_code == 200, response.text
            assert "chunks" in response.json()
        bad = client.post(
            "/api/search",
            headers=headers,
            params={"mode": "bm25"},
            json={"question": "detector", "top_k": 3},
        )
        assert bad.status_code == 422
        assert "检索模式" in bad.text
