/**
 * 把「当前在看哪篇论文 / 哪个会话」同步到地址栏，刷新或分享链接后能回到同一处。
 *
 * 只做最小实现：不引入路由库，只用 URLSearchParams + history.replaceState。
 * 参数命名取短名，避免地址过长：
 *   ?doc=<document_id>&page=<n>   打开的 PDF 与页码
 *   ?conv=<conversation_id>       当前会话
 */

export interface UrlState {
  doc: string | null;
  page: number | null;
  conv: string | null;
}

const EMPTY: UrlState = { doc: null, page: null, conv: null };

export function parseUrlState(search: string): UrlState {
  const params = new URLSearchParams(search.startsWith("?") ? search.slice(1) : search);
  const doc = params.get("doc");
  const conv = params.get("conv");
  const rawPage = Number(params.get("page"));
  return {
    doc: doc || null,
    page: Number.isInteger(rawPage) && rawPage > 0 ? rawPage : null,
    conv: conv || null,
  };
}

export function serializeUrlState(state: UrlState): string {
  const params = new URLSearchParams();
  if (state.doc) {
    params.set("doc", state.doc);
    if (state.page) params.set("page", String(state.page));
  }
  if (state.conv) params.set("conv", state.conv);
  const query = params.toString();
  return query ? `?${query}` : "";
}

/** 合并补丁：显式传 null 表示删除该参数。 */
export function mergeUrlState(base: UrlState, patch: Partial<UrlState>): UrlState {
  return { ...base, ...patch };
}

/** 地址栏同步失败（例如 file:// 或沙箱禁用 history）不应影响业务。 */
export function applyUrlState(state: UrlState): void {
  if (typeof window === "undefined") return;
  const next = `${window.location.pathname}${serializeUrlState(state)}${window.location.hash}`;
  const current = `${window.location.pathname}${window.location.search}${window.location.hash}`;
  if (next === current) return;
  try {
    window.history.replaceState(null, "", next);
  } catch {
    // 忽略：地址栏只是便利功能，失败时保持原地址
  }
}

export const emptyUrlState = (): UrlState => ({ ...EMPTY });