import { memo, useMemo, useRef } from "react";
import type { ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Evidence } from "./types";

interface MdNode {
  type: string;
  value?: string;
  url?: string;
  children?: MdNode[];
}

/** Turn `[1]` markers into links the renderer can intercept. */
function citationLinks() {
  return (tree: MdNode) => {
    function walk(node: MdNode) {
      if (
        !node.children ||
        ["link", "linkReference", "code", "inlineCode", "html"].includes(node.type)
      )
        return;
      node.children = node.children.flatMap((child) => {
        if (child.type !== "text" || !child.value) {
          walk(child);
          return [child];
        }
        const result: MdNode[] = [];
        const text = child.value;
        let last = 0;
        for (const match of text.matchAll(/\[(\d+)\]/g)) {
          const index = match.index!;
          if (index > last) result.push({ type: "text", value: text.slice(last, index) });
          result.push({
            type: "link",
            url: `#evidence-${match[1]}`,
            children: [{ type: "text", value: match[0] }],
          });
          last = index + match[0].length;
        }
        if (last < text.length) result.push({ type: "text", value: text.slice(last) });
        return result;
      });
      node.children.forEach(walk);
    }
    walk(tree);
  };
}

// Module-level so ReactMarkdown keeps its parsed plugin pipeline between renders.
const REMARK_PLUGINS = [remarkGfm, citationLinks];

interface Props {
  text: string;
  citations: Evidence[];
  onCitation: (e: Evidence) => void;
}

/**
 * Streaming answers re-render on every flush. Without memoisation each update
 * re-parses the whole Markdown document, which is what makes long answers feel
 * janky, so the heavy parts are cached here.
 */
function AnswerTextView({ text, citations, onCitation }: Props) {
  const byId = useMemo(() => new Map(citations.map((c) => [c.id, c])), [citations]);
  // Keep the callback out of the memo deps: callers pass an inline arrow.
  const handler = useRef(onCitation);
  handler.current = onCitation;

  const components = useMemo(
    () => ({
      img({ alt }: { alt?: string }) {
        return <span>{alt ? `[图片：${alt}]` : "[图片]"}</span>;
      },
      a({ href, children }: { href?: string; children?: ReactNode }) {
        const match = href?.match(/^#evidence-(\d+)$/);
        if (match) {
          const evidence = byId.get(Number(match[1]));
          return evidence ? (
            <button
              className="inline-citation"
              title={`${evidence.filename} · 第 ${evidence.page} 页`}
              onClick={() => handler.current(evidence)}
            >
              {children}
            </button>
          ) : (
            <span>{children}</span>
          );
        }
        return (
          <a href={href} target="_blank" rel="noreferrer noopener">
            {children}
          </a>
        );
      },
    }),
    [byId],
  );

  return (
    <div className="markdown">
      <ReactMarkdown remarkPlugins={REMARK_PLUGINS} components={components} skipHtml>
        {text}
      </ReactMarkdown>
    </div>
  );
}

export default memo(AnswerTextView);