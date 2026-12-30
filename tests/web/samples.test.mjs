// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { WEB } from "./env.mjs";

const { keptTables, sampleTables } = await import(`${WEB}model/js/utils/samples.js`);

const NOW = Date.parse("2026-12-30T02:00:00Z");
const field = (name, title, type = "text", more = {}) => ({ name, title, type, required: false, unique: false, ...(type === "text" ? { max_length: 200 } : {}), ...more });
const PEOPLE = {
  name: "nhan_su",
  title: "Nhân sự",
  label: "ho_ten",
  access: [],
  fields: [
    field("ma", "Mã nhân sự", "text", { unique: true, max_length: 6 }),
    field("ho_ten", "Họ và tên"),
    field("email", "Email"),
    field("dien_thoai", "Số điện thoại"),
    field("ngay_sinh", "Ngày sinh", "date"),
    field("luong", "Mức lương", "number", { max: 9_000_000 }),
    field("bac", "Bậc", "integer", { min: 1, max: 9, unique: true }),
    field("cap_tren", "Cấp trên", "reference", { entity: "nhan_su" }),
    field("phong", "Phòng", "reference", { entity: "phong" }),
    field("trang_thai", "Trạng thái", "choice", { choices: [{ value: "lam", title: "Đang làm" }, { value: "nghi", title: "Đã nghỉ" }] }),
  ],
};
const ROOMS = { name: "phong", title: "Phòng", label: "ten", access: [], fields: [field("ten", "Tên phòng")] };

test("dữ liệu mẫu hợp với tên, kiểu và quy tắc của trường", () => {
  const { nhan_su: people, phong: rooms } = sampleTables([PEOPLE, ROOMS], {}, NOW);

  assert.equal(people.length, 8);
  assert.deepEqual([people[0].ma, people[0].ho_ten, people[0].email], ["NS-001", "Nguyễn Thu Hà", "nguyen.thu.ha@example.com"]);
  assert.equal(new Set(people.map((row) => row.ma)).size, 8);
  assert.ok(people.every((row) => row.ma.length <= 6 && row.luong <= 9_000_000 && row.bac >= 1 && row.bac <= 9));
  assert.match(people[1].ngay_sinh, /^\d{4}-\d{2}-\d{2}$/);
  assert.ok(people.every((row) => row.cap_tren === null && rooms.some((room) => room.id === row.phong)));
  assert.deepEqual(rooms.map((row) => row.ten).slice(0, 2), ["Phòng 1", "Phòng 2"]);
});

test("mẫu có sẵn được giữ, trường mới có giá trị và liên kết không trỏ ra ngoài", () => {
  const given = { phong: [{ ten: "Kho" }], nhan_su: [{ ho_ten: "Đỗ Thanh Tâm", phong: 5, bo: "x" }] };
  const { nhan_su: people, phong: rooms } = sampleTables([PEOPLE, ROOMS], given, NOW);

  assert.deepEqual(rooms.map((row) => row.ten), ["Kho"]);
  assert.deepEqual([people[0].ho_ten, people[0].phong, people[0].email], ["Đỗ Thanh Tâm", 1, null]);
  assert.ok(!("bo" in people[0]));
});

test("đổi mô hình giữ dữ liệu đã nhập khi xem thử", () => {
  const tables = sampleTables([ROOMS], {}, NOW);
  tables.phong.push({ id: 9, ten: "Phòng vừa nhập", owner: "toi" });
  const wider = { ...ROOMS, fields: [...ROOMS.fields, field("tang", "Tầng", "integer")] };

  const { phong: rooms } = keptTables([wider], tables, {}, NOW);

  assert.deepEqual([rooms.length, rooms[8].ten, rooms[0].tang], [9, "Phòng vừa nhập", 12]);
});

test("lúc kết thúc sau lúc bắt đầu, nội dung không thành địa chỉ", () => {
  const fields = [field("noi_dung", "Nội dung"), field("tu", "Bắt đầu", "datetime"), field("den", "Kết thúc", "datetime"), field("muon", "Ngày mượn", "date"), field("tra", "Ngày trả", "date"), field("vao", "Giờ vào", "time"), field("ra", "Đến giờ", "time")];
  const { lich: rows } = sampleTables([{ name: "lich", title: "Lịch", label: "noi_dung", access: [], fields }], {}, NOW);

  assert.ok(rows.every((row) => row.den > row.tu && row.tra > row.muon && row.ra > row.vao));
  assert.equal(rows[0].noi_dung, "Họp giao ban tháng");
});
