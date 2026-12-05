"""Turn uploaded Word / text files into PDF so one pipeline serves every format.

The rest of the backend only understands PDF: ``parse_pdf`` reads text blocks with
coordinates, citations carry physical page numbers, and the viewer asks for a PDF
byte stream. Converting at the upload boundary keeps all of that unchanged.

Fonts
-----
Word documents are mostly Chinese, and PyMuPDF's built-in CJK font (the
``china-s`` name) draws *every* glyph one em wide, so Latin words come out
wide and line breaking cannot be measured accurately. A real CJK TrueType face
is therefore preferred: measurement and drawing then use the same metrics. When
no system font is found we fall back to the built-in face with em-width
measurement, which is uglier but still never overflows the page.
"""

from __future__ import annotations

import glob
import os

import pymupdf

from backend.docx_text import blocks_from_docx, blocks_from_text

SUPPORTED_SUFFIXES = (".pdf", ".docx", ".txt", ".md", ".markdown")

PAGE_WIDTH = 595.28
PAGE_HEIGHT = 841.89
MARGIN_X = 56.0
MARGIN_TOP = 64.0
MARGIN_BOTTOM = 64.0
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN_X

FALLBACK_FONT_NAME = "china-s"
EMBED_FONT_NAME = "PTF"

# size, space before the block, line height factor
_STYLE = {
    "title": (18.0, 0.0, 1.45),
    "h1": (15.0, 14.0, 1.45),
    "h2": (12.5, 10.0, 1.5),
    "h3": (11.5, 8.0, 1.5),
    "p": (10.5, 2.0, 1.65),
    "li": (10.5, 1.0, 1.6),
    "table": (9.5, 1.5, 1.55),
    "caption": (9.5, 3.0, 1.55),
}

_BREAKABLE = " \u3000"

_FONT_CANDIDATES = (
    os.environ.get("PAPERTRAIL_PDF_FONT", ""),
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "assets",
        "fonts",
        "NotoSansSC-Regular.ttf",
    ),
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/Deng.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/google-noto-sans-cjk-ttc-fonts/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc",
    "/usr/share/fonts/wqy-microhei/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
)

_GLOB_PATTERNS = (
    "/usr/share/fonts/**/*CJK*.tt?",
    "/usr/share/fonts/**/wqy*.tt?",
    "/usr/share/fonts/**/*hei*.tt?",
)

_font_cache = None


class _EmFont:
    """Built-in CJK face: every glyph is one em wide, so measure by length."""

    name = FALLBACK_FONT_NAME
    path = ""

    def text_length(self, text, size):
        return len(text) * size


def _candidate_paths():
    seen = set()
    for path in _FONT_CANDIDATES:
        if path and path not in seen:
            seen.add(path)
            yield path
    for pattern in _GLOB_PATTERNS:
        for path in sorted(glob.glob(pattern, recursive=True)):
            if path not in seen and path.lower().endswith((".ttf", ".otf", ".ttc")):
                seen.add(path)
                yield path


def load_font():
    """Return (font, path) with a CJK-capable face; path is empty for the built-in."""
    global _font_cache
    if _font_cache is not None:
        return _font_cache
    for path in _candidate_paths():
        if not os.path.exists(path):
            continue
        try:
            font = pymupdf.Font(fontfile=path)
        except Exception:
            continue
        # A face without CJK glyphs would silently lose Chinese text.
        try:
            if not font.has_glyph(ord("中")) or font.text_length("中文", 10.0) < 19.0:
                continue
        except Exception:
            continue
        _font_cache = (font, path)
        return _font_cache
    _font_cache = (_EmFont(), "")
    return _font_cache


def _tokenize(text):
    """Split into CJK characters and latin words so wrapping stays readable."""
    tokens, buffer = [], []
    for char in text:
        if char in _BREAKABLE:
            if buffer:
                tokens.append("".join(buffer))
                buffer = []
            tokens.append(char)
        elif ord(char) < 128:
            buffer.append(char)
        else:
            if buffer:
                tokens.append("".join(buffer))
                buffer = []
            tokens.append(char)
    if buffer:
        tokens.append("".join(buffer))
    return tokens


def _split_oversized(font, token, size, width):
    """Hard-split a token that cannot fit on one line (long URLs, ids)."""
    pieces, current = [], ""
    for char in token:
        if current and font.text_length(current + char, size) > width:
            pieces.append(current)
            current = char
        else:
            current += char
    if current:
        pieces.append(current)
    return pieces


def _wrap(font, text, size, width):
    lines = []
    for paragraph in text.split("\n"):
        current = ""
        for token in _tokenize(paragraph):
            if font.text_length(token, size) > width:
                if current.strip():
                    lines.append(current.rstrip())
                pieces = _split_oversized(font, token, size, width)
                lines.extend(pieces[:-1])
                current = pieces[-1] if pieces else ""
                continue
            candidate = current + token
            if not current or font.text_length(candidate, size) <= width:
                current = candidate
            else:
                lines.append(current.rstrip())
                current = "" if token in _BREAKABLE else token
        lines.append(current.rstrip())
    return [line for line in lines if line] or [""]


def _new_page(document, font_path):
    page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    if font_path:
        page.insert_font(fontname=EMBED_FONT_NAME, fontfile=font_path)
    return page


def build_pdf(blocks, title=""):
    """Render blocks into a paginated A4 PDF and return its bytes."""
    if not blocks:
        raise ValueError("没有可排版的内容")

    font, font_path = load_font()
    draw_name = EMBED_FONT_NAME if font_path else FALLBACK_FONT_NAME

    document = pymupdf.open()
    if title:
        document.set_metadata({"title": title[:200]})
    page = _new_page(document, font_path)
    cursor = MARGIN_TOP

    for kind, text in blocks:
        size, before, factor = _STYLE.get(kind, _STYLE["p"])
        line_height = size * factor
        cursor += before
        for line in _wrap(font, text, size, CONTENT_WIDTH):
            if cursor + line_height > PAGE_HEIGHT - MARGIN_BOTTOM:
                page = _new_page(document, font_path)
                cursor = MARGIN_TOP
            page.insert_text(
                (MARGIN_X, cursor + size),
                line,
                fontname=draw_name,
                fontsize=size,
            )
            cursor += line_height
        cursor += 1.5

    # Embedding a full CJK face costs ~5 MB per file; subsetting keeps uploads at
    # a few kB, which matters for the 30 MB upload limit and the 40 GB disk.
    if font_path:
        try:
            document.subset_fonts()
        except Exception:  # pragma: no cover - older MuPDF builds
            pass

    payload = document.tobytes(garbage=3, deflate=True)
    document.close()
    if not payload:
        raise ValueError("转换 PDF 失败")
    return payload


def display_name(filename):
    """Keep the original file name for the library list, without the path."""
    return (filename or "paper.pdf").replace("\\", "/").split("/")[-1][:255]


def convert_to_pdf(filename, data):
    """Return PDF bytes for a supported upload; PDFs pass through untouched."""
    name = display_name(filename)
    lowered = name.lower()

    if lowered.endswith(".pdf"):
        if not data:
            raise ValueError("文件是空的")
        return data

    if not data:
        raise ValueError("文件是空的")

    if lowered.endswith(".docx"):
        blocks = blocks_from_docx(data)
    elif lowered.endswith((".txt", ".md", ".markdown")):
        blocks = blocks_from_text(data, markdown=not lowered.endswith(".txt"))
    else:
        raise ValueError("仅支持 PDF、Word（.docx）、纯文本（.txt/.md）")

    return build_pdf(blocks, title=name.rsplit(".", 1)[0])
