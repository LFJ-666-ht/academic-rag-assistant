"""Extract ordered text blocks from a Word (.docx) file.

The output is a neutral block list so the PDF renderer does not depend on the
docx library, and the docx layer does not depend on PyMuPDF.

Block kinds: title, h1, h2, h3, li, p, table, caption.
"""

from __future__ import annotations

import io
import re

MAX_BLOCKS = 20000
MAX_CHARS = 4_000_000

_HEADING_STYLES = {
    "heading 1": "h1",
    "heading 2": "h2",
    "heading 3": "h3",
    "heading 4": "h3",
    "heading 5": "h3",
    "标题 1": "h1",
    "标题 2": "h2",
    "标题 3": "h3",
    "标题 4": "h3",
    "标题 5": "h3",
    "title": "title",
    "subtitle": "h2",
    "标题": "title",
}

_SPACE = re.compile(r"[ \t\u00a0\u3000]+")


def _clean(text):
    """Collapse per-run whitespace while keeping paragraph intent."""
    flat = _SPACE.sub(" ", text.replace("\r", "").replace("\x0b", "\n")).strip()
    return flat


def _kind_of(paragraph):
    style = (paragraph.style.name if paragraph.style is not None else "") or ""
    key = style.strip().lower()
    if key in _HEADING_STYLES:
        return _HEADING_STYLES[key]
    name = key
    if name.startswith("heading"):
        return "h3"
    # Outline level is more reliable than the (translated) style name.
    pPr = paragraph._p.pPr
    if pPr is not None and pPr.outlineLvl is not None:
        try:
            level = int(pPr.outlineLvl.val) + 1
        except (TypeError, ValueError):
            level = 0
        if 1 <= level <= 3:
            return f"h{level}"
    if pPr is not None and pPr.numPr is not None:
        return "li"
    if "list" in name or "列表" in name:
        return "li"
    return "p"


def _table_rows(table):
    rows = []
    for row in table.rows:
        cells, seen = [], set()
        for cell in row.cells:
            # A merged cell reports the same underlying element several times.
            if id(cell._tc) in seen:
                continue
            seen.add(id(cell._tc))
            cells.append(_clean(cell.text))
        line = " | ".join(part for part in cells if part)
        if line:
            rows.append(line)
    return rows


def blocks_from_docx(data):
    """Return [(kind, text), ...] for a .docx byte string."""
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover - dependency is declared
        raise ValueError("缺少 python-docx，无法解析 Word 文件") from exc

    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:
        raise ValueError("无法解析 Word 文件，请确认是 .docx 格式") from exc

    from docx.table import Table
    from docx.text.paragraph import Paragraph

    blocks, total = [], 0
    body = document.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            paragraph = Paragraph(child, document)
            text = _clean(paragraph.text)
            if not text:
                continue
            blocks.append((_kind_of(paragraph), text))
        elif tag == "tbl":
            for line in _table_rows(Table(child, document)):
                blocks.append(("table", line))
        else:
            continue
        total += len(blocks[-1][1])
        if len(blocks) > MAX_BLOCKS or total > MAX_CHARS:
            raise ValueError("Word 文档内容过多，请拆分后上传")
    if not blocks:
        raise ValueError("Word 文档中没有可提取的文字，可能是纯图片或空文档")
    return blocks


def blocks_from_text(data, markdown=False):
    """Return blocks for a plain text or Markdown byte string."""
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError("无法识别文本编码，请转成 UTF-8 后上传")

    if "\x00" in text:
        raise ValueError("文件不是纯文本，请确认格式")

    blocks = []
    for raw in text.splitlines():
        line = _clean(raw)
        if not line:
            continue
        if markdown:
            heading = re.match(r"^(#{1,6})\s+(.*)$", line)
            if heading:
                level = min(len(heading.group(1)), 3)
                blocks.append((f"h{level}", heading.group(2).strip()))
                continue
            if line.startswith(("- ", "* ", "+ ")):
                blocks.append(("li", line[2:].strip()))
                continue
        blocks.append(("p", line))
    if not blocks:
        raise ValueError("文本文件是空的")
    return blocks
