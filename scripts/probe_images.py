"""Probe an image-generation model without starting the backend.

Why this exists: Ark replaced the Seedream 4.x family with 5.x, so a stale
``SEEDREAM_MODEL`` fails with a 404 that the UI can only summarise. This script
posts one request per model id and prints the provider's own error text, so a
wrong id or an unactivated model is obvious in seconds.

Usage:
    python scripts/probe_images.py --model doubao-seedream-5-0-flash-251015
    python scripts/probe_images.py            # uses SEEDREAM_MODEL from .env

Only one request per model is sent; nothing is retried automatically.
"""

from __future__ import annotations

import argparse
import base64
import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASE = "https://ark.cn-beijing.volces.com/api/v3"


def mask(value):
    if not value:
        return "(空)"
    return f"{value[:8]}…（{len(value)} 位）"


def post_once(client, base, key, payload, timeout):
    return client.post(
        f"{base.rstrip('/')}/images/generations",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json=payload,
        timeout=timeout,
        follow_redirects=False,
    )


def save_image(client, entry, out_dir, stem):
    """Accept inline base64 or a download URL; both appear across Ark models."""
    if entry.get("b64_json"):
        raw = base64.b64decode(entry["b64_json"], validate=True)
    elif entry.get("url"):
        response = client.get(entry["url"], follow_redirects=True, timeout=60)
        response.raise_for_status()
        raw = response.content
    else:
        raise ValueError("响应里既没有 b64_json 也没有 url")

    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        suffix = ".png"
    elif raw.startswith(b"\xff\xd8\xff"):
        suffix = ".jpg"
    else:
        suffix = ".bin"

    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{stem}{suffix}"
    path.write_bytes(raw)
    return path, len(raw)


def probe(model, args, client, out_dir):
    payload = {
        "model": model,
        "prompt": args.prompt,
        "size": args.size,
        "response_format": "b64_json",
        "watermark": not args.no_watermark,
    }
    if args.extra_fields:
        payload["sequential_image_generation"] = "disabled"
        payload["stream"] = False

    print(f"\n=== {model} ===")
    print(f"    size={args.size}  watermark={not args.no_watermark}")
    try:
        response = post_once(client, args.base, args.key, payload, args.timeout)
    except httpx.HTTPError as exc:
        print(f"    ✗ 网络错误：{exc}")
        return False

    print(f"    HTTP {response.status_code}")
    if response.status_code >= 400:
        try:
            error = response.json().get("error", {})
        except Exception:
            error = {}
        code = error.get("code", "")
        message = error.get("message", "") or response.text[:300]
        print(f"    ✗ {code}: {message}")
        if code == "ModelNotOpen":
            print("      → 该模型未在方舟控制台开通，去「开通管理」点开通")
        elif "Parameter" in code or "InvalidParameter" in response.text:
            print("      → 参数不兼容，试试 --size 1024x1024 或 --no-extra-fields")
        elif "Authentication" in code:
            print("      → 密钥无效，检查 --key 或 SEEDREAM_API_KEY")
        return False

    try:
        data = response.json()["data"]
        path, size = save_image(client, data[0], out_dir, model.replace("/", "_"))
    except Exception as exc:
        print(f"    ✗ 响应无法解析：{exc}")
        print(f"      body: {response.text[:300]}")
        return False

    print(f"    ✓ 已保存 {path}（{size / 1024:.1f} KB）")
    return True


def main(argv=None):
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description="逐个测试图像模型的可用性")
    parser.add_argument("--model", action="append", help="模型 ID，可重复；默认读 SEEDREAM_MODEL")
    parser.add_argument("--key", default=os.getenv("SEEDREAM_API_KEY", ""))
    parser.add_argument("--base", default=os.getenv("SEEDREAM_BASE_URL", DEFAULT_BASE))
    parser.add_argument("--prompt", default="a simple blue geometric diagram, white background")
    parser.add_argument("--size", default=os.getenv("SEEDREAM_SIZE", "2K"))
    parser.add_argument("--no-watermark", action="store_true")
    parser.add_argument(
        "--no-extra-fields",
        dest="extra_fields",
        action="store_false",
        help="不发送 sequential_image_generation / stream（新模型不接受时用）",
    )
    parser.add_argument("--out", default="probe-images", help="图片保存目录")
    parser.add_argument("--timeout", type=float, default=180.0)
    args = parser.parse_args(argv)

    models = args.model or [os.getenv("SEEDREAM_MODEL", "").strip()]
    models = [m for m in models if m]
    if not models:
        print("没有可测试的模型：请用 --model 指定，或在 .env 里设置 SEEDREAM_MODEL")
        return 2
    if not args.key:
        print("缺少密钥：请在 .env 设置 SEEDREAM_API_KEY，或用 --key 传入")
        return 2

    print(f"base  : {args.base}")
    print(f"key   : {mask(args.key)}")
    print(f"models: {', '.join(models)}")

    out_dir = (ROOT / args.out).resolve()
    ok = False
    with httpx.Client() as client:
        for model in models:
            ok = probe(model, args, client, out_dir) or ok

    print("\n结论：" + ("至少一个模型可用" if ok else "全部失败，请按上面的提示处理"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
