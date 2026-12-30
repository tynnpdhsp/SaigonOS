// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { WEB } from "./env.mjs";

const { memorySource } = await import(`${WEB}model/js/services/memory.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);
const { explained } = await import(`${WEB}shared/js/utils/errors.js`);

const ALL = ["create", "delete", "read", "update"];
const DATA = {
  title: "Quản lý thiết bị",
  entities: [
    {
      name: "thiet_bi",
      title: "Thiết bị",
      label: "ten",
      fields: [
        { name: "ma", title: "Mã", type: "text", required: true, unique: true, max_length: 10 },
        { name: "ten", title: "Tên", type: "text", required: false, unique: false, max_length: 200 },
        { name: "phong", title: "Phòng", type: "reference", entity: "phong", required: false, unique: false },
        { name: "gia", title: "Giá", type: "number", min: 0, required: false, unique: false },
      ],
      access: [
        { roles: ["quan-ly"], allow: ALL, own: false },
        { roles: ["nhan-vien"], allow: ALL, own: true },
      ],
    },
    {
      name: "phong",
      title: "Phòng",
      label: "ten",
      fields: [{ name: "ten", title: "Tên phòng", type: "text", required: true, unique: false, max_length: 200 }],
      access: [{ roles: ["quan-ly"], allow: ALL, own: false }],
    },
  ],
};
for (const entity of DATA.entities) {
  Object.assign(entity, { parts: [], part_of: null, linked: {}, rules: [], automations: [] });
  entity.fields.forEach((field) => Object.assign(field, { show_when: [], editors: [] }));
}
const ASKED = { words: [], filters: [], sort: [], page: 1, size: 20 };
let tables;
let saved;

function as(role) {
  const model = new Model(DATA, { sub: "toi", preferred_username: "tmanh", realm_access: { roles: [role] } });
  return { model, things: model.entity("thiet_bi"), rooms: model.entity("phong"), source: memorySource(model, tables, (all) => (saved = all)) };
}

const row = (id, values, owner = "toi") => ({ id, owner, owner_name: owner, created_at: "2026-12-30T01:00:00Z", updated_at: "2026-12-30T01:00:00Z", ...values });
const codes = ({ rows }) => rows.map((item) => item.ma);

beforeEach(() => {
  saved = null;
  tables = {
    phong: [row(1, { ten: "Phòng Đào tạo" }), row(2, { ten: "Phòng Ăn" }), row(3, { ten: "Phòng Dự án" })],
    thiet_bi: [
      row(1, { ma: "A1", ten: "Máy in Ánh Dương", phong: 1, gia: 500 }),
      row(2, { ma: "A2", ten: "Máy chiếu", phong: 2, gia: null }, "nguoi-khac"),
      row(3, { ma: "A3", ten: "Đầu đọc", phong: 3, gia: 90 }),
    ],
  };
});

test("danh sách tìm không dấu, lọc, sắp xếp tiếng Việt và để giá trị trống ở cuối", async () => {
  const { model, things, source } = as("quan-ly");
  const list = (changes) => source.listRows(model, things, { ...ASKED, ...changes });

  assert.deepEqual(codes(await list({ words: ["may", "anh"] })), ["A1"]);
  assert.deepEqual(codes(await list({ filters: [["phong", "eq", "2"]] })), ["A2"]);
  assert.deepEqual(codes(await list({ sort: ["phong"] })), ["A2", "A3", "A1"]);
  assert.deepEqual(codes(await list({ sort: ["-gia"] })), ["A1", "A3", "A2"]);
  assert.deepEqual(codes(await list({ sort: ["gia"] })), ["A3", "A1", "A2"]);
  const second = await list({ size: 2, page: 2 });
  assert.deepEqual([codes(second), second.total], [["A1"], 3]);
});

test("mỗi vai trò chỉ thấy dòng và bảng được phép", async () => {
  const { model, things, source } = as("nhan-vien");
  const { rows } = await source.listRows(model, things, ASKED);

  assert.deepEqual(rows.map((item) => item.ma), ["A3", "A1"]);
  assert.equal(rows[0].phongRow, null);
  await assert.rejects(source.rowOf(model, things, "2"), /Không tìm thấy/);
});

test("lỗi khi lưu được giải thích như lỗi của cơ sở dữ liệu", async () => {
  const { model, things, source } = as("quan-ly");
  const refusal = async (values) => {
    const error = await source.createRow(things, values).then(() => null, (found) => found);
    const { field, text } = explained(error, model, things);
    return [field?.name, text];
  };

  assert.deepEqual(await refusal({ ten: "Không mã" }), ["ma", "Hãy nhập giá trị."]);
  assert.deepEqual(await refusal({ ma: "A1" }), ["ma", "Giá trị này đã được dùng."]);
  assert.deepEqual(await refusal({ ma: "A-quá-dài-10" }), ["ma", "Giá trị trống hoặc dài hơn mức cho phép."]);
  assert.deepEqual(await refusal({ ma: "A9", gia: -1 }), ["gia", "Giá trị nằm ngoài khoảng cho phép."]);
  assert.equal(saved, null);
});

test("thêm, sửa, xóa đổi dữ liệu và báo cho trang ngoài giữ lại", async () => {
  const { model, things, rooms, source } = as("quan-ly");

  assert.equal(await source.createRow(things, { ma: "A4", phong: 1 }), 4);
  await source.updateRow(things, tables.thiet_bi[3], { ten: "Loa" });
  const added = await source.rowOf(model, things, 4);
  assert.deepEqual([added.ten, added.owner, added.phongRow.ten], ["Loa", "toi", "Phòng Đào tạo"]);
  const error = await source.deleteRow(rooms, tables.phong[0]).then(() => null, (found) => found);
  assert.equal(explained(error, model, rooms).text, "Dữ liệu này đang được dùng ở phần thiết bị nên chưa xóa được.");
  await source.deleteRow(things, added);
  assert.deepEqual(saved.thiet_bi.map((item) => item.id), [1, 2, 3]);
});
