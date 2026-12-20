import { defineConfig, devices } from "@playwright/test";

/**
 * E2E 只覆盖浏览器层的关键链路（连接、渲染、懒加载面板），
 * 接口全部在用例里用 route 拦截，因此不需要后端、不调用真实模型。
 * 使用本机已安装的 Edge（channel: msedge），避免下载 Playwright 自带浏览器。
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [["list"]],
  use: {
    baseURL: "http://127.0.0.1:4173",
    trace: "off",
    ...devices["Desktop Chrome"],
    // 本地用已安装的 Edge；CI 里用 Playwright 自带的 Chromium
    ...(process.env.CI ? {} : { channel: "msedge" }),
  },
  webServer: {
    command: "npx vite preview --host 127.0.0.1 --port 4173 --strictPort",
    url: "http://127.0.0.1:4173",
    reuseExistingServer: true,
    timeout: 120_000,
  },
});