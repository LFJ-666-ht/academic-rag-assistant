import type { Answer, ChatEvent, Depth, ImageConfig, ImageDraft, ImageJob, ImageSubmission, Paper, Question } from "./types.ts";
import type { TranslationConfig, TranslationDetail, TranslationJob, TranslationSubmission } from "./types.ts";
import type { ReadingProgress, ReadingUpdate } from "./types.ts";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function errorDetail(body: unknown, status: number): string {
  const detail =
    body && typeof body === "object" && "detail" in body
      ? body.detail
      : undefined;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail
      .map((x) => (typeof x?.msg === "string" ? x.msg : "请求参数不正确"))
      .join("；");
  const messages: Record<number, string> = {
    401: "访问令牌无效，请重新连接。",
    404: "论文或接口不存在，请刷新列表后重试。",
    413: "文件太大，请选择不超过 30 MiB 的 PDF。",
    415: "请上传 PDF 文件。",
    502: "后端或模型服务暂时不可用，请检查后端终端。",
  };
  return messages[status] || `请求失败（HTTP ${status}），请查看后端日志。`;
}

export class RagApi {
  token: string;
  base: string;
  // Kept only for this connected page; allows a dialog to reopen an uncertain submission.
  pendingAnalysisSubmission: { request_id: string; document_ids: string[] } | null = null;
  pendingImageSubmission: ImageSubmission | null = null;
  pendingTranslationSubmission: TranslationSubmission | null = null;
  private controllers = new Set<AbortController>();
  private disposed = false;
  constructor(token: string, base = "") {
    this.token = token;
    this.base = base.replace(/\/$/, "");
  }
  dispose() {
    this.disposed = true;
    this.controllers.forEach((c) => c.abort());
    this.controllers.clear();
  }
  async request<T>(
    path: string,
    init: RequestInit = {},
    timeout = 20000,
    blob = false,
    cache: RequestCache = "no-store",
  ): Promise<T> {
    if (this.disposed) throw new ApiError("连接已关闭。");
    const controller = new AbortController();
    this.controllers.add(controller);
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      controller.abort();
    }, timeout);
    try {
      const headers = new Headers(init.headers);
      headers.set("X-API-Key", this.token);
      const response = await fetch(this.base + path, {
        ...init,
        headers,
        signal: controller.signal,
        cache,
      });
      if (!response.ok) {
        let body: unknown;
        try {
          body = await response.json();
        } catch {
          body = null;
        }
        throw new ApiError(errorDetail(body, response.status), response.status);
      }
      return (await (blob ? response.blob() : response.json())) as T;
    } catch (err) {
      if (err instanceof ApiError) throw err;
      if (timedOut)
        throw new ApiError(
          "等待超时。后端可能仍在处理，请查看终端；上传时先刷新列表确认结果。",
        );
      if (controller.signal.aborted) throw new ApiError("已结束本次等待。");
      throw new ApiError(
        "无法连接后端。请确认 run_backend.py 正在运行，且端口为 8000。",
      );
    } finally {
      clearTimeout(timer);
      this.controllers.delete(controller);
    }
  }
  documents() {
    return this.request<{ documents: Paper[] }>("/api/documents");
  }
  reading(documentId: string) {
    return this.request<ReadingProgress>(`/api/documents/${encodeURIComponent(documentId)}/reading`);
  }
  saveReading(documentId: string, update: ReadingUpdate) {
    return this.request<ReadingProgress>(`/api/documents/${encodeURIComponent(documentId)}/reading`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(update),
    });
  }
  health() {
    return this.request<{ status: string; version: string }>("/api/health");
  }
  upload(file: File) {
    const form = new FormData();
    form.append("file", file);
    return this.request<Paper>(
      "/api/documents",
      { method: "POST", body: form },
      600000,
    );
  }
  delete(id: string) {
    return this.request<{ deleted: boolean }>(
      `/api/documents/${encodeURIComponent(id)}`,
      { method: "DELETE" },
      120000,
    );
  }
  chat(body: Question) {
    return this.request<Answer>(
      "/api/chat",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
      300000,
    );
  }
  async chatStream(body: Question, onEvent: (event: ChatEvent) => void, idleMs = 360000, conversation?: { id: string; requestId: string }): Promise<Answer> {
    if (this.disposed) throw new ApiError("连接已关闭。");
    const controller = new AbortController();
    this.controllers.add(controller);
    let timedOut = false;
    let timer: ReturnType<typeof setTimeout>;
    const resetIdle = () => {
      clearTimeout(timer);
      timer = setTimeout(() => { timedOut = true; controller.abort(); }, idleMs);
    };
    let reader: ReadableStreamDefaultReader<Uint8Array> | undefined;
    let buffer = "";
    const decodeLine = (line: string): Answer | undefined => {
      if (!line.trim()) return;
      let event: ChatEvent;
      try { event = JSON.parse(line) as ChatEvent; }
      catch { throw new ApiError("响应格式不正确，请确认前后端已同时更新。", 502); }
      if (!event || typeof event !== "object") throw new ApiError("模型响应格式不正确。", 502);
      if (event.type === "error") throw new ApiError(event.message || "生成失败。", event.status || 502);
      if (event.type === "done") {
        if (!event.answer || typeof event.answer.answer !== "string" ||
            !Array.isArray(event.answer.citations) || !Array.isArray(event.answer.evidence))
          throw new ApiError("最终回答格式不正确。", 502);
        return event.answer;
      }
      if (event.type === "delta" && typeof event.text === "string") onEvent(event);
      else if (event.type === "progress" && typeof event.message === "string") onEvent(event);
      else throw new ApiError("无法识别模型响应，请确认前后端版本一致。", 502);
    };
    resetIdle();
    try {
      const response = await fetch(this.base + (conversation ? `/api/conversations/${encodeURIComponent(conversation.id)}/stream` : "/api/chat/stream"), {
        method: "POST", headers: { "Content-Type": "application/json", "X-API-Key": this.token },
        body: JSON.stringify(conversation ? { question: body.question, top_k: body.top_k, request_id: conversation.requestId } : body), signal: controller.signal, cache: "no-store",
      });
      if (!response.ok) {
        const detail: unknown = await response.json().catch(() => null);
        throw new ApiError(errorDetail(detail, response.status), response.status);
      }
      if (!response.body) throw new ApiError("浏览器未收到响应流，请重试。");
      reader = response.body.getReader();
      const decoder = new TextDecoder();
      while (true) {
        const { value, done } = await reader.read();
        if (value) resetIdle();
        buffer += decoder.decode(value, { stream: !done });
        let newline: number;
        while ((newline = buffer.indexOf("\n")) >= 0) {
          const line = buffer.slice(0, newline);
          buffer = buffer.slice(newline + 1);
          const answer = decodeLine(line);
          if (answer) return answer;
        }
        if (done) {
          const answer = decodeLine(buffer);
          if (answer) return answer;
          throw new ApiError("连接中断，未收到完成确认。已收到的正文只是未校验草稿；请核对平台记录后重试。");
        }
      }
    } catch (err) {
      if (err instanceof ApiError) throw err;
      if (timedOut) throw new ApiError("长时间未收到响应，已结束等待。后端可能仍在处理，请核对平台记录后重试。");
      if (controller.signal.aborted) throw new ApiError("已结束本次等待。");
      throw new ApiError("连接中断。请确认后端仍在运行；已收到的正文只是未校验草稿。");
    } finally {
      clearTimeout(timer!);
      if (reader) {
        await reader.cancel().catch(() => undefined);
        reader.releaseLock();
      }
      this.controllers.delete(controller);
    }
  }
  private pdfCache = new Map<string, Blob>();

  pdf(id: string) {
    return this.request<Blob>(
      `/api/documents/${encodeURIComponent(id)}/file`,
      {},
      120000,
      true,
      // 允许走浏览器缓存：再次打开同一篇时命中 ETag，不再整份下载
      "default",
    );
  }

  /**
   * 原文按文档缓存在内存里（最近 3 篇）。服务器带宽有限，重复下载大 PDF
   * 是“每次打开都慢”的主因；命中缓存后不再发请求。
   * 缓存 Blob 而不是 Uint8Array：pdf.js 会转移 TypedArray 的所有权。
   */
  async pdfBlob(id: string): Promise<Blob> {
    const hit = this.pdfCache.get(id);
    if (hit) {
      this.pdfCache.delete(id);
      this.pdfCache.set(id, hit);
      return hit;
    }
    const blob = await this.pdf(id);
    this.pdfCache.set(id, blob);
    if (this.pdfCache.size > 3) {
      const oldest = this.pdfCache.keys().next().value;
      if (oldest) this.pdfCache.delete(oldest);
    }
    return blob;
  }
  imageConfig() {
    return this.request<ImageConfig>("/api/images/config");
  }
  sourcePage(documentId: string, page: number) {
    return this.request<{ page: number; original: string }>(
      `/api/documents/${encodeURIComponent(documentId)}/pages/${page}`,
    );
  }
  translationConfig() {
    return this.request<TranslationConfig>("/api/translations/config");
  }
  translations() {
    return this.request<{ translations: TranslationJob[] }>("/api/translations");
  }
  translation(id: string) {
    return this.request<TranslationDetail>(`/api/translations/${encodeURIComponent(id)}`);
  }
  translate(body: TranslationSubmission) {
    return this.request<TranslationDetail>("/api/translations", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }
  cancelTranslation(id: string) {
    return this.request<TranslationDetail>(`/api/translations/${encodeURIComponent(id)}/cancel`, { method: "POST" });
  }
  translationFile(id: string) {
    return this.request<Blob>(`/api/translations/${encodeURIComponent(id)}/file`, {}, 120000, true);
  }
  images() {
    return this.request<{ images: ImageJob[] }>("/api/images");
  }
  imagePrompt(body: Question) {
    return this.request<ImageDraft>("/api/images/prompt", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }, 300000);
  }
  generateImage(body: ImageSubmission) {
    return this.request<ImageJob>("/api/images", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }
  imageFile(id: string) {
    return this.request<Blob>(`/api/images/${encodeURIComponent(id)}/file`, {}, 120000, true);
  }
}

export function emptyPages(paper: Paper): number[] {
  try {
    const x =
      typeof paper.empty_pages === "string"
        ? JSON.parse(paper.empty_pages)
        : paper.empty_pages;
    return Array.isArray(x)
      ? x.filter((n) => Number.isInteger(n) && n > 0)
      : [];
  } catch {
    return [];
  }
}

export function makeQuestion(
  question: string,
  topK: number,
  scope: "all" | "selected",
  selected: string[],
  depth: Depth = "auto",
): Question {
  if (!question.trim()) throw new ApiError("先写下你的问题。");
  if (question.trim().length > 2000)
    throw new ApiError("问题请控制在 2000 字以内。");
  if (scope === "selected" && !selected.length)
    throw new ApiError("请至少选择一篇论文，或切换到全部论文。");
  if (scope === "selected" && selected.length > 100)
    throw new ApiError("指定范围最多选择 100 篇论文。");
  return {
    question: question.trim(),
    top_k: topK,
    document_ids: scope === "all" ? null : [...selected],
    // auto 是后端的默认值，省略字段可让请求体保持最小。
    ...(depth === "auto" ? {} : { depth }),
  };
}
