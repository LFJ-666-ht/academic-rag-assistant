"""Multi-format uploads: Word and text are laid out into PDF, then reuse the pipeline."""

import io
from contextlib import contextmanager
from uuid import uuid4

import pymupdf
import pytest
from docx import Document
from fastapi.testclient import TestClient
from helpers import FakeModels

from backend.convert import SUPPORTED_SUFFIXES, convert_to_pdf
from backend.core import KnowledgeBase, Settings
from backend.docx_text import blocks_from_docx, blocks_from_text
from backend.main import create_app

TOKEN = "multiformat-test-token"


def docx_bytes():
    document = Document()
    document.add_heading("Solar Blind UV Detector", level=0)
    document.add_heading("摘要", level=1)
    document.add_paragraph("本文研究 254 nm 波段的探测器暗电流特性。")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "指标"
    table.cell(0, 1).text = "数值"
    table.cell(1, 0).text = "暗电流"
    table.cell(1, 1).text = "1.2 nA"
    document.add_paragraph("结论：暗电流随偏压升高。")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def test_docx_blocks_keep_order_and_tables():
    blocks = blocks_from_docx(docx_bytes())
    kinds = [kind for kind, _ in blocks]
    texts = [text for _, text in blocks]
    assert kinds[0] == "title"
    assert any(kind == "table" for kind in kinds)
    assert any("暗电流 | 1.2 nA" in text for text in texts)
    assert "254 nm" in "".join(texts)
    # Title comes before the abstract heading, which comes before body text.
    assert texts.index("摘要") < next(i for i, t in enumerate(texts) if "254 nm" in t)


def test_docx_becomes_paginated_pdf():
    payload = convert_to_pdf("论文.docx", docx_bytes())
    with pymupdf.open(stream=payload, filetype="pdf") as doc:
        assert len(doc) >= 1
        text = "".join(page.get_text() for page in doc).replace("\n", "")
    assert "254 nm" in text
    assert "暗电流" in text


def test_long_docx_spans_multiple_pages():
    document = Document()
    for index in range(120):
        document.add_paragraph(f"第 {index} 段：太阳能盲紫外探测器的暗电流与偏压关系。" * 3)
    buffer = io.BytesIO()
    document.save(buffer)
    payload = convert_to_pdf("long.docx", buffer.getvalue())
    with pymupdf.open(stream=payload, filetype="pdf") as doc:
        assert len(doc) > 1


def test_markdown_and_text_are_supported():
    markdown = convert_to_pdf("notes.md", "# 标题\n\n正文 中文测试 内容".encode())
    with pymupdf.open(stream=markdown, filetype="pdf") as doc:
        assert "中文测试" in doc[0].get_text()

    plain = convert_to_pdf("notes.txt", "第一行\n第二行 254 nm".encode("utf-8"))
    with pymupdf.open(stream=plain, filetype="pdf") as doc:
        assert "254 nm" in doc[0].get_text()


def test_pdf_passes_through_unchanged():
    with pymupdf.open() as source:
        source.new_page().insert_text((50, 50), "unchanged")
        original = source.tobytes()
    assert convert_to_pdf("paper.pdf", original) is original


def test_unsupported_suffix_rejected():
    assert ".doc" not in SUPPORTED_SUFFIXES
    with pytest.raises(ValueError):
        convert_to_pdf("scan.doc", b"\xd0\xcf\x11\xe0")
    with pytest.raises(ValueError):
        convert_to_pdf("broken.docx", b"not a zip")


def _right_edges(payload):
    with pymupdf.open(stream=payload, filetype="pdf") as doc:
        return [
            line["bbox"][2]
            for page in doc
            for block in page.get_text("dict")["blocks"]
            for line in block.get("lines", [])
        ]


def test_converted_pdf_stays_small():
    """An embedded CJK face must be subsetted, otherwise every file is ~5 MB."""
    payload = convert_to_pdf("论文.docx", docx_bytes())
    assert len(payload) < 300_000


def test_text_stays_inside_the_margins():
    from backend.convert import CONTENT_WIDTH, MARGIN_X

    payload = convert_to_pdf("论文.docx", docx_bytes())
    edges = _right_edges(payload)
    assert edges, "转换后的 PDF 没有文本"
    # Font metrics and drawing must agree, otherwise lines run past the margin.
    assert max(edges) <= MARGIN_X + CONTENT_WIDTH + 1


def test_builtin_font_fallback_still_fits(monkeypatch):
    """Servers without a CJK font fall back to the built-in face."""
    from backend import convert

    monkeypatch.setattr(convert, "_font_cache", None)
    monkeypatch.setattr(convert, "_candidate_paths", lambda: iter(()))
    payload = convert.convert_to_pdf("论文.docx", docx_bytes())
    edges = _right_edges(payload)
    assert max(edges) <= convert.MARGIN_X + convert.CONTENT_WIDTH + 1
    with pymupdf.open(stream=payload, filetype="pdf") as doc:
        assert "254" in doc[0].get_text()


def test_blocks_from_text_rejects_binary():
    with pytest.raises(ValueError):
        blocks_from_text(b"PK\x03\x04\x00\x00binary")


@contextmanager
def _client(tmp_path):
    """TestClient must run the lifespan: it installs the token map and stores."""
    kb = KnowledgeBase(Settings(tmp_path), FakeModels())
    app = create_app(kb=kb, api_tokens={TOKEN: "tester"}, generator=object())
    try:
        with TestClient(app) as client:
            yield kb, client
    finally:
        kb.close()


def test_upload_endpoint_accepts_docx(tmp_path):
    with _client(tmp_path) as (_, client):
        response = client.post(
            "/api/documents",
            headers={"X-API-Key": TOKEN},
            files={
                "file": (
                    "论文.docx",
                    docx_bytes(),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["filename"] == "论文.docx"

        documents = client.get("/api/documents", headers={"X-API-Key": TOKEN}).json()
        assert len(documents["documents"]) == 1

        pdf_response = client.get(
            f"/api/documents/{body['document_id']}/file", headers={"X-API-Key": TOKEN}
        )
        assert pdf_response.status_code == 200
        with pymupdf.open(stream=pdf_response.content, filetype="pdf") as doc:
            assert len(doc) >= 1
            assert "254 nm" in "".join(page.get_text() for page in doc)


def test_upload_endpoint_rejects_unknown_format(tmp_path):
    with _client(tmp_path) as (_, client):
        response = client.post(
            "/api/documents",
            headers={"X-API-Key": TOKEN},
            files={"file": ("paper.doc", b"legacy", "application/msword")},
        )
        assert response.status_code == 415
        assert "Word" in response.text


def test_research_upload_task_accepts_docx(tmp_path):
    """The workbench uploads through the asynchronous /api/uploads task endpoint."""
    import time

    with _client(tmp_path) as (_, client):
        response = client.post(
            "/api/uploads",
            headers={"X-API-Key": TOKEN},
            data={"request_id": str(uuid4())},
            files={"file": ("论文.docx", docx_bytes(), "application/octet-stream")},
        )
        assert response.status_code == 202, response.text
        job_id = response.json()["id"]

        status = ""
        for _ in range(60):
            job = client.get(f"/api/uploads/{job_id}", headers={"X-API-Key": TOKEN}).json()
            status = job["status"]
            if status in {"succeeded", "failed", "interrupted"}:
                break
            time.sleep(0.1)
        assert status == "succeeded", job


def test_research_upload_task_rejects_unknown_format(tmp_path):
    with _client(tmp_path) as (_, client):
        response = client.post(
            "/api/uploads",
            headers={"X-API-Key": TOKEN},
            data={"request_id": str(uuid4())},
            files={"file": ("paper.doc", b"legacy", "application/msword")},
        )
        assert response.status_code == 415
