import test from "node:test";
import assert from "node:assert/strict";
import { requestId } from "../src/ids.ts";

test("requestId 生成符合 RFC 4122 v4 的 id", () => {
  const pattern = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
  for (let i = 0; i < 50; i += 1) {
    assert.match(requestId(), pattern);
  }
});

test("requestId 不重复，可用于任务幂等键", () => {
  const ids = new Set(Array.from({ length: 500 }, () => requestId()));
  assert.equal(ids.size, 500);
});

test("requestId 不依赖 crypto.randomUUID（HTTP 源上不可用）", () => {
  const original = globalThis.crypto?.randomUUID;
  // Emulate a non-secure origin where randomUUID is missing.
  Object.defineProperty(globalThis.crypto, "randomUUID", { value: undefined, configurable: true });
  try {
    assert.match(requestId(), /^[0-9a-f]{8}-/);
  } finally {
    if (original) {
      Object.defineProperty(globalThis.crypto, "randomUUID", { value: original, configurable: true });
    }
  }
});