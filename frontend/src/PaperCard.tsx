import { FileText, Languages, Trash2 } from "lucide-react";
import type { RagApi } from "./api";
import { emptyPages } from "./api";
import type { Paper, ReadingProgress } from "./types";
import ReadingCard from "./ReadingCard";

interface Props {
  paper: Paper;
  /** 指定论文范围时才显示勾选框 */
  selectable: boolean;
  selected: boolean;
  busy: boolean;
  api: RagApi | null | undefined;
  onSelect: (checked: boolean) => void;
  onOpen: () => void;
  onNote: () => void;
  onTranslate?: (documentId: string, page: number) => void;
  onRemove: () => void;
  onReadingChange: (reading: ReadingProgress) => void;
  onUnauthorized: () => void;
}

/** 文献列表中的一张卡片：标题、统计、操作入口与阅读进度。 */
export default function PaperCard({
  paper,
  selectable,
  selected,
  busy,
  api,
  onSelect,
  onOpen,
  onNote,
  onTranslate,
  onRemove,
  onReadingChange,
  onUnauthorized,
}: Props) {
  const missing = emptyPages(paper).length;
  return (
    <article className={`paper ${selected ? "paper-selected" : ""}`}>
      <div className="paper-top">
        {selectable ? (
          <input
            type="checkbox"
            aria-label={`选择 ${paper.filename}`}
            checked={selected}
            disabled={busy}
            onChange={(event) => onSelect(event.target.checked)}
          />
        ) : (
          <div className="pdf-icon">
            <FileText size={17} />
          </div>
        )}
        <button className="paper-name" title={paper.filename} onClick={onOpen}>
          {paper.filename.replace(/\.pdf$/i, "")}
        </button>
      </div>
      <div className="paper-meta">
        <span>{paper.pages} 页</span>
        <span>·</span>
        <span>{paper.chunk_count} 个片段</span>
        <button
          className="text-button paper-translate"
          aria-label={`笔记 ${paper.filename}`}
          onClick={onNote}
        >
          笔记
        </button>
        {onTranslate && (
          <button
            className="text-button paper-translate"
            aria-label={`翻译 ${paper.filename}`}
            onClick={() => onTranslate(paper.document_id, 1)}
          >
            <Languages size={13} />
            翻译
          </button>
        )}
        <button
          className="icon-button delete-paper"
          aria-label={`删除 ${paper.filename}`}
          disabled={busy}
          onClick={onRemove}
        >
          <Trash2 size={14} />
        </button>
      </div>
      {api && (
        <ReadingCard
          api={api}
          paper={paper}
          onChange={onReadingChange}
          onRead={onOpen}
          onUnauthorized={onUnauthorized}
        />
      )}
      {missing > 0 && (
        <div className="ocr-note" title={`第 ${emptyPages(paper).join("、")} 页尚未进行 OCR`}>
          {missing} 页无文本，尚未 OCR
        </div>
      )}
    </article>
  );
}