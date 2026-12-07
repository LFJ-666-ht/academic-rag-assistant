"""The image adapter must survive provider differences: base64 or url, tunable size."""

import base64
import json

import httpx
import pymupdf
import pytest

from backend.generation import GenerationError
from backend.images import Seedream


def png():
    pix = pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 20, 20))
    pix.clear_with(240)
    return pix.tobytes("png")


def install(monkeypatch, handle):
    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs)
    )


def base_env(monkeypatch, model="m"):
    monkeypatch.setenv("SEEDREAM_API_KEY", "k")
    monkeypatch.setenv("SEEDREAM_MODEL", model)
    monkeypatch.setenv("SEEDREAM_BASE_URL", "https://example.test/api/v3")


def test_provider_accepts_download_url(monkeypatch):
    """Some models return a CDN url instead of inline base64."""
    base_env(monkeypatch)
    monkeypatch.setenv("SEEDREAM_IMAGE_HOSTS", "cdn.test")

    def handle(request):
        if str(request.url).endswith("/images/generations"):
            return httpx.Response(200, json={"data": [{"url": "https://cdn.test/a.png"}]})
        assert str(request.url) == "https://cdn.test/a.png"
        return httpx.Response(200, content=png())

    install(monkeypatch, handle)
    assert Seedream()("x") == (png(), "png")


def test_unlisted_image_url_is_not_fetched(monkeypatch):
    """An unknown host must be refused instead of requested (SSRF guard)."""
    base_env(monkeypatch)
    calls = []

    def handle(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"data": [{"url": "http://169.254.169.254/latest"}]})

    install(monkeypatch, handle)
    with pytest.raises(GenerationError):
        Seedream()("x")
    assert calls == ["https://example.test/api/v3/images/generations"]


def test_payload_honours_env_overrides(monkeypatch):
    base_env(monkeypatch, "newer-model")
    monkeypatch.setenv("SEEDREAM_SIZE", "1024x1024")
    monkeypatch.setenv("SEEDREAM_WATERMARK", "0")
    monkeypatch.setenv("SEEDREAM_EXTRA_FIELDS", "0")
    seen = {}

    def handle(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(png()).decode()}]})

    install(monkeypatch, handle)
    Seedream()("x")
    assert seen == {
        "model": "newer-model",
        "prompt": "x",
        "size": "1024x1024",
        "response_format": "b64_json",
        "watermark": False,
    }


def test_payload_keeps_legacy_fields_by_default(monkeypatch):
    base_env(monkeypatch)
    seen = {}

    def handle(request):
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(png()).decode()}]})

    install(monkeypatch, handle)
    Seedream()("x")
    assert seen["size"] == "2K"
    assert seen["watermark"] is True
    assert seen["sequential_image_generation"] == "disabled"
    assert seen["stream"] is False


def test_provider_error_surfaces_code_and_message(monkeypatch):
    """A wrong model id must say why, not only "404"."""
    base_env(monkeypatch)

    def handle(request):
        return httpx.Response(
            404,
            json={"error": {"code": "ModelNotOpen", "message": "account has not activated it"}},
        )

    install(monkeypatch, handle)
    with pytest.raises(GenerationError) as error:
        Seedream()("x")
    text = str(error.value)
    assert "ModelNotOpen" in text
    assert "activated" in text


def test_free_text_error_body_is_not_echoed(monkeypatch):
    """Non-JSON bodies may contain internals, so they stay hidden."""
    base_env(monkeypatch)

    def handle(request):
        return httpx.Response(500, text="secret-token and internal stack")

    install(monkeypatch, handle)
    with pytest.raises(GenerationError) as error:
        Seedream()("x")
    assert "secret-token" not in str(error.value)
