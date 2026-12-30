// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { WEB } from "./env.mjs";

const { paired, unbroken } = await import(`${WEB}shared/js/utils/names.js`);
const seen = (text) => text.replaceAll("\u00a0", "~");

test("họ tên không bị ngắt giữa, danh sách ngắt được sau dấu phẩy", () => {
  assert.equal(seen(unbroken("Bùi Khánh Linh, Lê Quốc Đạt")), "Bùi~Khánh~Linh, Lê~Quốc~Đạt");
});

test("hai chữ cuối đi liền nhau, trừ khi chữ quá dài", () => {
  assert.equal(seen(paired("Máy chiếu Panasonic PT-LB305")), "Máy chiếu Panasonic~PT-LB305");
  assert.equal(seen(paired("Phỏng vấn")), "Phỏng~vấn");
  assert.equal(seen(paired("Tải về bao-cao-tong-hop-nam-2026.docx")), "Tải về bao-cao-tong-hop-nam-2026.docx");
});
