// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { WEB } from "./env.mjs";

const { ledger } = await import(`${WEB}model/js/utils/ledger.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);
const { castOf, keptTables, sampleTables } = await import(`${WEB}model/js/utils/samples.js`);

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

test("ngày trong mẫu tính theo ngày làm việc quanh hôm nay", () => {
  const visit = { name: "lich", title: "Lịch", label: "ten", access: [], fields: [field("ten", "Tên"), field("ngay", "Ngày", "date"), field("luc", "Lúc", "datetime"), field("nam", "Năm", "integer")] };
  const days = (now, shifts) => sampleTables([visit], { lich: shifts.map((ngay) => ({ ten: "a", ngay })) }, Date.parse(now)).lich.map((row) => row.ngay);

  assert.deepEqual(days("2026-12-30T02:00:00Z", ["-3", "-2", "0", "+2", "+3", "+8"]), ["2026-12-25", "2026-12-28", "2026-12-30", "2027-01-01", "2027-01-04", "2027-01-11"]);
  assert.deepEqual(days("2027-01-02T02:00:00Z", ["-1", "0", "+1"]), ["2027-01-01", "2027-01-04", "2027-01-05"]);
  assert.deepEqual(days("2027-01-03T02:00:00Z", ["-5", "0", "+5"]), ["2026-12-28", "2027-01-04", "2027-01-11"]);

  const [row] = sampleTables([visit], { lich: [{ ten: "a", luc: "+1 08:30", nam: "year+1", ngay: "2020-01-05", created_at: "-2 09:00" }] }, NOW).lich;
  assert.deepEqual([row.luc, row.nam, row.ngay, row.created_at], ["2026-12-31T08:30:00+07:00", 2027, "2020-01-05", "2026-12-28T02:00:00.000Z"]);
});

test("dòng mẫu ở giữa quy trình có đủ các bước đã qua và người đã bấm", () => {
  const field_ = (name, type, more = {}) => ({ name, title: name, type, required: false, unique: false, editors: [], show_when: [], ...more });
  const act = (name, from, to, by, more = {}) => ({ name, title: name, from: [from], to, by: by.map((doer) => ({ own: false, roles: [], unit: false, person: null, ...doer })), when: [], fields: [], optional: [], note: "optional", votes: null, side: false, owner_too: false, style: "primary", ...more });
  const states = ["soan", "cho", "xong", "huy"].map((name) => ({ name, title: name.toUpperCase(), color: null, editable: name === "soan" }));
  const actions = [act("gui", "soan", "cho", [{ own: true }]), act("ky", "cho", "xong", [{ roles: ["a.sep"] }], { votes: 2, fields: ["nguoi_ky"] }), act("huy", "soan", "huy", [{ own: true }], { side: true, note: "required" })];
  const entity = { name: "don", title: "Đơn", label: "ten", part_of: null, parts: [], linked: {}, rules: [], comments: false, tells: true, views: [], tabs: [], prints: [], automations: [], access: [{ roles: ["a.nv", "a.sep"], allow: ["create", "read"], own: false, unit: false, person: null }], workflow: { states, actions }, fields: [field_("ten", "text", { max_length: 200 }), field_("nguoi_ky", "person", { role: "a.sep" }), field_("so", "code", { pattern: "{number:2:year}", at: "xong" })] };
  const cast = castOf(["a.nv", "a.sep"]);
  const model = new Model({ title: "A", entities: [entity] }, { sub: "nguoi-1", realm_access: { roles: ["a.nv"] } });
  const given = { don: [{ ten: "a", owner: "nguoi-1", state: "xong", nguoi_ky: "nguoi-2", created_at: "-3 08:30" }, { ten: "b", owner: "nguoi-1", state: "huy" }, { ten: "c", owner: "nguoi-1", state: "soan" }] };
  const tables = keptTables(model.entities, {}, given, Date.now(), cast);
  ledger(model, tables, null, cast).fill();
  const steps = (row) => tables["~"].steps.filter((step) => step.row === row).map((step) => [step.action, step.actor, step.to_state]);

  assert.deepEqual(steps(1), [["gui", "nguoi-1", "cho"], ["ky", "nguoi-2", null], ["ky", "nguoi-2", "xong"]]);
  assert.deepEqual([steps(2), steps(3)], [[["huy", "nguoi-1", "huy"]], []]);
  assert.deepEqual(tables.don.map((row) => row.so ?? null), ["01", null, null]);
  assert.equal(tables.don[0].state_at, tables["~"].steps[2].at);
  ledger(model, tables, null, cast).fill();
  assert.equal(tables["~"].steps.length, 4);
});
