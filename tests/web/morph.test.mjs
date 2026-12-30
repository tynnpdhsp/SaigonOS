// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { WEB } from "./env.mjs";

const { live, watchPresses } = await import(`${WEB}shared/js/components/morph.js`);

globalThis.Node = { TEXT_NODE: 3 };
const page = new EventTarget();
watchPresses(page);
const fire = (...names) => names.forEach((name) => page.dispatchEvent(new Event(name)));
const pause = (time = 5) => new Promise((resolve) => setTimeout(resolve, time));

function counted() {
  let count = 0;
  const part = live(() => ({ nodeType: Node.TEXT_NODE, nodeName: "#text", data: String((count += 1)) }));
  return { part, shown: () => part.node.data };
}

test("vẽ lại ngay khi không nhấn chuột", () => {
  const { part, shown } = counted();
  part.refresh();
  assert.equal(shown(), "2");
});

test("chờ thả chuột rồi vẽ một lần cho mọi thay đổi", async () => {
  const { part, shown } = counted();
  fire("pointerdown");
  part.refresh();
  part.refresh();
  assert.equal(shown(), "1");
  fire("pointerup");
  assert.equal(shown(), "1");
  await pause();
  assert.equal(shown(), "2");
});

test("việc của lượt bấm được vẽ ngay", async () => {
  const { part, shown } = counted();
  fire("pointerdown");
  part.refresh();
  fire("pointerup", "click");
  part.refresh();
  assert.equal(shown(), "2");
  await pause();
  assert.equal(shown(), "3");
});

test("chọn trong danh sách của trình duyệt không có lúc thả chuột", async () => {
  const { part, shown } = counted();
  fire("pointerdown", "change");
  part.refresh();
  assert.equal(shown(), "2");
});

test("giữ chuột lâu thì không chờ nữa", async () => {
  const { part, shown } = counted();
  fire("pointerdown");
  part.refresh();
  await pause(700);
  assert.equal(shown(), "2");
});
