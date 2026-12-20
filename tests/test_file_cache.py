"""原文下载的缓存协商：ETag 与 304，避免重复传输大文件。"""

from fastapi.testclient import TestClient
from helpers import pdf

from backend.main import create_app


def make_client(kb):
    app = create_app(
        kb,
        lambda q, e, _depth="auto": "结论 [1]",
        {"a" * 20: "alice", "b" * 20: "bob"},
    )
    return TestClient(app)


def uploaded(client, headers):
    response = client.post(
        "/api/documents", headers=headers, files={"file": ("x.pdf", pdf(), "application/pdf")}
    )
    assert response.status_code == 200, response.text
    return response.json()["document_id"]


def test_file_response_sets_cache_headers(kb):
    with make_client(kb) as client:
        headers = {"X-API-Key": "a" * 20}
        did = uploaded(client, headers)
        response = client.get(f"/api/documents/{did}/file", headers=headers)
        assert response.status_code == 200
        assert "max-age=600" in response.headers["cache-control"]
        assert response.headers["etag"]


def test_matching_etag_returns_304_without_body(kb):
    with make_client(kb) as client:
        headers = {"X-API-Key": "a" * 20}
        did = uploaded(client, headers)
        first = client.get(f"/api/documents/{did}/file", headers=headers)
        etag = first.headers["etag"]

        again = client.get(
            f"/api/documents/{did}/file",
            headers={**headers, "If-None-Match": etag},
        )
        assert again.status_code == 304
        assert again.content == b""
        assert again.headers["etag"] == etag


def test_stale_etag_returns_full_body(kb):
    with make_client(kb) as client:
        headers = {"X-API-Key": "a" * 20}
        did = uploaded(client, headers)
        response = client.get(
            f"/api/documents/{did}/file",
            headers={**headers, "If-None-Match": 'W/"stale"'},
        )
        assert response.status_code == 200
        assert response.content.startswith(b"%PDF")


def test_other_user_cannot_read_file(kb):
    with make_client(kb) as client:
        alice = {"X-API-Key": "a" * 20}
        did = uploaded(client, alice)
        response = client.get(f"/api/documents/{did}/file", headers={"X-API-Key": "b" * 20})
        assert response.status_code == 404
