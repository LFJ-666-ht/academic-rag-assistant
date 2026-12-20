import test from "node:test";
import assert from "node:assert/strict";
import { mergeUrlState, parseUrlState, serializeUrlState } from "../src/urlState.ts";

test("解析地址参数：文档、页码与会话", () => {
  assert.deepEqual(parseUrlState("?doc=abc&page=3&conv=c1"), {
    doc: "abc",
    page: 3,
    conv: "c1",
  });
});

test("无参数或非法页码时回退为 null", () => {
  assert.deepEqual(parseUrlState(""), { doc: null, page: null, conv: null });
  assert.deepEqual(parseUrlState("?doc=abc&page=0"), { doc: "abc", page: null, conv: null });
  assert.deepEqual(parseUrlState("?doc=abc&page=x"), { doc: "abc", page: null, conv: null });
  assert.deepEqual(parseUrlState("?doc=&conv="), { doc: null, page: null, conv: null });
});

test("序列化：只有页码没有文档时不写 page", () => {
  assert.equal(serializeUrlState({ doc: null, page: 5, conv: null }), "");
  assert.equal(serializeUrlState({ doc: "abc", page: 5, conv: null }), "?doc=abc&page=5");
  assert.equal(serializeUrlState({ doc: null, page: null, conv: "c1" }), "?conv=c1");
});

test("合并补丁：null 表示删除", () => {
  const base = { doc: "abc", page: 2, conv: "c1" };
  assert.deepEqual(mergeUrlState(base, { doc: null, page: null }), {
    doc: null,
    page: null,
    conv: "c1",
  });
  assert.deepEqual(mergeUrlState(base, { page: 9 }), { doc: "abc", page: 9, conv: "c1" });
});

test("往返一致", () => {
  const state = { doc: "0f0e", page: 12, conv: "c9" };
  assert.deepEqual(parseUrlState(serializeUrlState(state)), state);
});