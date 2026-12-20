import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";

const TOKEN = "e2e-test-token-0123456789";

const PAPER = {
  document_id: "11111111-1111-4111-8111-111111111111",
  filename: "测试论文.pdf",
  pages: 5,
  chunk_count: 9,
  status: "ready",
  created_at: "2026-12-01T00:00:00",
  reading: {
    status: "reading",
    last_page: 2,
    furthest_page: 3,
    progress_percent: 60,
    updated_at: "2026-12-01T10:00:00",
  },
};

/** 所有接口都在本地拦截，测试不依赖后端与模型。 */
async function mockApi(page: Page) {
  const json = (route: Route, body: unknown) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) });

  await page.route("**/api/**", (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path === "/api/health") return json(route, { status: "ok", version: "0.8.0" });
    if (path === "/api/documents") return json(route, { documents: [PAPER] });
    if (path === "/api/retrieval/config") return json(route, { available: true });
    if (path === "/api/images/config") return json(route, { enabled: false });
    if (path === "/api/translations/config")
      return json(route, { enabled: true, model: "mock", max_pages: 50 });
    if (path === "/api/translations") return json(route, { translations: [] });
    if (path.startsWith("/api/glossaries/"))
      return json(route, { language: "zh", entries: [], revision: 0 });
    if (path.startsWith("/api/translations/")) return json(route, {});
    if (path.endsWith("/file")) {
      // 极简 PDF：只为打开阅读器，不校验渲染质量
      const pdf = [
        "%PDF-1.4",
        "1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj",
        "2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj",
        "3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj",
        "trailer<</Root 1 0 R>>",
        "%%EOF",
      ].join("\n");
      return route.fulfill({ status: 200, contentType: "application/pdf", body: pdf });
    }
    if (path.startsWith("/api/documents/")) return json(route, { notes: [], bookmarks: [] });
    if (path.startsWith("/api/conversations")) return json(route, { conversations: [] });
    return json(route, {});
  });
}

async function connect(page: Page) {
  await mockApi(page);
  await page.goto("/");
  await page.getByRole("button", { name: "连接知识库" }).first().click();
  await page.getByLabel(/访问令牌|令牌/).fill(TOKEN);
  await page.getByRole("button", { name: /连接|进入/ }).last().click();
  await expect(page.getByText("已连接知识库")).toBeVisible();
}

test("未连接时显示欢迎页与连接入口", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  await expect(page.getByRole("button", { name: "连接知识库" }).first()).toBeVisible();
  await expect(page.getByText("让每一次提问")).toBeVisible();
});

test("令牌过短时给出提示，不发起连接", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  await page.getByRole("button", { name: "连接知识库" }).first().click();
  const input = page.getByLabel(/访问令牌|令牌/);
  await input.fill("short");
  await page.getByRole("button", { name: /连接|进入/ }).last().click();
  await expect(page.getByText(/至少 16 位/)).toBeVisible();
});

test("连接后渲染文献列表，翻译面板按需加载", async ({ page }) => {
  await connect(page);
  await expect(page.getByText("测试论文")).toBeVisible();
  await expect(page.getByText("60%")).toBeVisible();

  await page.getByRole("button", { name: "论文翻译" }).click();
  // 懒加载块加载完成后，面板标题与「开始翻译」按钮应出现
  await expect(page.getByRole("heading", { name: "论文翻译" })).toBeVisible();
  await expect(page.getByRole("button", { name: /开始翻译/ })).toBeVisible();
});

test("打开论文后地址栏记录 doc，刷新连接可直达该论文", async ({ page }) => {
  await connect(page);
  await page.getByRole("button", { name: /测试论文/ }).first().click();
  await expect(page.getByRole("button", { name: "关闭原文" })).toBeVisible();
  await expect.poll(() => new URL(page.url()).searchParams.get("doc")).toBe(PAPER.document_id);
  const page_param = new URL(page.url()).searchParams.get("page");
  expect(Number(page_param)).toBeGreaterThan(0);

  await page.reload();
  await page.getByRole("button", { name: "连接知识库" }).first().click();
  await page.getByLabel(/访问令牌|令牌/).fill(TOKEN);
  await page.getByRole("button", { name: /连接|进入/ }).last().click();
  // 地址栏里的 doc 在连接完成后被恢复，直接打开阅读器
  await expect(page.getByRole("button", { name: "关闭原文" })).toBeVisible();
});