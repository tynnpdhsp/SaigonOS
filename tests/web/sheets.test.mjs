// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { WEB } from "./env.mjs";

const { readSheets } = await import(`${WEB}shared/js/sheets/files.js`);
const { cellShown, fits, matched, Names, rowFrom, valueFrom } = await import(`${WEB}shared/js/sheets/rows.js`);
const { writeCsv } = await import(`${WEB}shared/js/sheets/csv.js`);
const { writeXlsx } = await import(`${WEB}shared/js/sheets/xlsx.js`);
const { choicesIn, columnsIn, guessed } = await import(`${WEB}console/js/model/guess.js`);
const { Published, tableFromSheet } = await import(`${WEB}console/js/model/manifest.js`);
const { startingRows } = await import(`${WEB}console/js/model/startrows.js`);
const { sheetColumns } = await import(`${WEB}model/js/utils/cells.js`);

const NBSP = "\u00a0";
const COLUMNS = [
  { title: "Tên thiết bị", kind: "text" },
  { title: "Giá", kind: "number" },
  { title: "Năm", kind: "plain" },
  { title: "Ngày mua", kind: "date" },
  { title: "Kiểm kê lúc", kind: "datetime" },
  { title: "Giờ mở", kind: "time" },
];
const ROWS = [
  ["Máy chiếu <Epson> & màn", 12_500_000, 2024, "2024-02-29", "2026-12-30T08:15", "07:30"],
  ['Bàn "gỗ sồi"\ncó ngăn kéo', 0.25, 1999, "1999-12-31", null, null],
  ["Ghế xoay", null, null, null, "2026-01-01T00:00", "23:59"],
];
const file = async (blob, name) => new File([await blob.arrayBuffer()], name);

test("file Excel tự ghi đọc lại được đúng từng ô", async () => {
  const [sheet] = await readSheets(await file(await writeXlsx("Thiết bị: 2026/1", COLUMNS, ROWS), "thiet-bi.xlsx"));

  assert.equal(sheet.name, "Thiết bị  2026 1");
  assert.deepEqual(sheet.titles, COLUMNS.map(({ title }) => title));
  assert.deepEqual(sheet.rows.map(({ line }) => line), [2, 3, 4]);
  const cells = sheet.rows.map(({ cells: given }) => Array.from({ length: 6 }, (_, at) => given[at] ?? null));
  assert.deepEqual(cells[0], ROWS[0]);
  assert.deepEqual(cells[1], ROWS[1]);
  assert.deepEqual(cells[2], [...ROWS[2].slice(0, 4), "2026-01-01", "23:59"]);
});

test("file CSV giữ dấu phẩy, dấu nháy và xuống dòng trong ô", async () => {
  const rows = [["Bàn, ghế", 'Cỡ "lớn"\nmàu nâu'], ["Tủ", null]];
  const [sheet] = await readSheets(await file(writeCsv([{ title: "Tên" }, { title: "Mô tả" }], rows), "do-dung.csv"));

  assert.deepEqual(sheet.rows, [{ line: 2, cells: rows[0] }, { line: 3, cells: rows[1] }]);
  const [other] = await readSheets(new File(["Tên;Giá\r\nBàn;1.500.000\r\n"], "gia.csv"));
  assert.deepEqual([other.titles, other.rows[0].cells], [["Tên", "Giá"], ["Bàn", "1.500.000"]]);
});

test("dòng tên của bảng nằm trên dòng tiêu đề được bỏ qua", async () => {
  const [sheet] = await readSheets(new File(["Danh mục tài sản,\r\n,\r\nMã,Tên\r\nA1,Bàn\r\n"], "tai-san.csv"));
  assert.deepEqual([sheet.titles, sheet.rows], [["Mã", "Tên"], [{ line: 4, cells: ["A1", "Bàn"] }]]);

  const [single] = await readSheets(new File(["Tên phòng\r\nPhòng 1\r\n"], "phong.csv"));
  assert.deepEqual([single.titles, single.rows.length], [["Tên phòng"], 1]);
  await assert.rejects(readSheets(new File(["Tên\r\n"], "trong.csv")), /không có dòng dữ liệu nào/);
});

test("ô được đọc theo kiểu của trường, ô sai có lý do", () => {
  const field = (type, more = {}) => ({ title: "Trường", type, max_length: 5, show_when: [], ...more });
  const color = field("choice", { choices: [{ value: "ban", title: "Bàn" }, { value: "ban_2", title: "Bán" }, { value: "den", title: "Đèn" }] });

  assert.equal(valueFrom(field("number"), "1.500.000,5"), 1_500_000.5);
  assert.equal(valueFrom(field("integer"), 12), 12);
  assert.equal(valueFrom(field("date"), "2026-12-30T00:00"), "2026-12-30");
  assert.equal(valueFrom(field("date"), "30/12/2026"), "2026-12-30");
  assert.equal(valueFrom(field("datetime"), "2026-12-30"), "2026-12-30T00:00:00+07:00");
  assert.equal(valueFrom(field("time"), "8:05"), "08:05");
  assert.deepEqual([valueFrom(field("boolean"), "Có"), valueFrom(field("boolean"), "không")], [true, false]);
  assert.deepEqual([valueFrom(color, "bán"), valueFrom(color, "BÀN"), valueFrom(color, "den")], ["ban_2", "ban", "den"]);
  assert.deepEqual(valueFrom({ ...color, type: "multi_choice" }, "Đèn; Bán, đèn"), ["den", "ban_2"]);
  for (const [bad, cell] of [["integer", 1.5], ["integer", "nhiều"], ["date", "30/02/2026"], ["boolean", "chắc"], ["text", "dài quá"], ["choice", "Tủ"]]) {
    assert.ok(!fits(bad === "choice" ? color : field(bad), cell), bad);
  }
  const { values, problems } = rowFrom([{ field: field("date", { name: "ngay", title: "Ngày", required: true }), at: 0, fallback: null }, { field: field("text", { name: "ten", title: "Tên", required: true }), at: null, fallback: null }], ["không rõ"]);
  assert.deepEqual(values, { ngay: null, ten: null });
  assert.deepEqual(problems, ['Ngày: "không rõ" không phải là ngày, ví dụ 31/12/2026', "Tên: chưa có giá trị"]);
});

test("tên khác dấu được phân biệt, gõ thiếu dấu vẫn tìm được", () => {
  const names = new Names();
  names.add("Nguyễn Văn Hà", 1);
  names.add("Nguyễn Văn Hạ", 2);
  names.add("Trần Minh Anh", 3);
  names.add(null, 4);

  assert.deepEqual(names.find("nguyễn văn hạ"), [2]);
  assert.deepEqual(names.find("Nguyen Van Ha"), [1, 2]);
  assert.deepEqual([names.find("tran minh anh"), names.find("Lê Lan"), names.find("")], [[3], [], []]);
});

test("ô chọn nhiều nhận từng tên, kể cả tên có sẵn dấu phẩy", () => {
  const names = new Names();
  ["Tầng 1, nhà A", "Tầng 2", "Tầng 3, nhà B"].forEach((name, index) => names.add(name, index + 1));
  const field = { title: "Các phòng", type: "reference", many: true };

  assert.deepEqual(valueFrom(field, "Tầng 2, Tầng 1, nhà A", names), [2, 1]);
  assert.deepEqual(valueFrom(field, "tầng 3, nhà B; Tầng 2\nTầng 2", names), [3, 2]);
  assert.throws(() => valueFrom(field, "Tầng 2, Tầng 9", names), /không tìm thấy dữ liệu này/);
  assert.ok(!fits(field, "Tầng 2"));
});

test("cột của file ghép với trường cùng tên, tên không dấu dùng khi không có tên đúng", () => {
  const fields = [{ name: "nam", title: "Năm" }, { name: "nam_2", title: "Nam" }, { name: "gia", title: "Giá" }, { name: "ghi_chu", title: "Ghi chú" }, { name: "khac", title: "Khác" }];

  assert.deepEqual(matched(fields, ["Nam", "NĂM", "Giá (đồng)", "ghi chu", null]), [1, 0, 2, 3, null]);
});

test("kiểu của cột được đoán theo phần lớn các ô", () => {
  const many = (value, count = 20) => Array.from({ length: count }, () => value);

  assert.equal(guessed("Số lượng", ["1", "2.500"]).type, "integer");
  assert.equal(guessed("Đơn giá", [1.5, 2]).type, "number");
  assert.equal(guessed("Ngày mua", [...many("30/12/2026", 4), "không rõ"]).type, "date");
  assert.equal(guessed("Ngày mua", ["30/12/2026", "2026-12-31", "không rõ"]).type, "text");
  assert.equal(guessed("Lúc nhận", ["2026-12-30T08:00", "2026-12-31"]).type, "datetime");
  assert.equal(guessed("Giờ mở", ["08:00", "9:30"]).type, "time");
  assert.equal(guessed("Còn dùng", ["Có", "không", "x"]).type, "boolean");
  assert.equal(guessed("Điện thoại", [900000001, "0900 000 002"]).type, "text");
  assert.equal(guessed("Mã vạch", ["0012", "0013"]).type, "text");
  assert.deepEqual(guessed("Email", ["a@example.com"]), { type: "text", format: "email" });
  assert.deepEqual(guessed("Mã số", ["A1", "A2"]), { type: "text", unique: true });
  assert.equal(guessed("Trạng thái", [...many("Mới", 5), ...many("Cũ", 5)]).type, "choice");
  assert.equal(guessed("Trạng thái", [...many("Mới", 5), ...many("Cũ", 5)], true).type, "text");
  assert.equal(guessed("Ghi chú", ["dòng một\ndòng hai"]).type, "long_text");
  assert.deepEqual(choicesIn(["Bàn", "bàn ", "Bán"]), ["Bàn", "Bán"]);
});

test("bảng mới lấy trường từ các cột và nhớ cột nào thuộc trường nào", () => {
  const titles = ["STT", "Mã", "Tên thiết bị", "Loại", "Năm sản xuất", ""];
  const rows = Array.from({ length: 8 }, (_, index) => [index + 1, `TB-${index}`, `Máy ${index}`, index % 2 ? "Bàn" : "Bán", 2020 + index, null]);
  const columns = columnsIn(titles, rows, 60);
  assert.deepEqual(columns.map(({ used, naming = false }) => [used, naming]), [[false, false], [true, false], [true, true], [true, false], [true, false], [false, false]]);

  const manifest = { name: "kho", roles: [{ name: "kho.quan-ly", description: "Quản lý" }], entities: [] };
  const entity = tableFromSheet(manifest, new Published(null), { title: "Thiết bị", file: "tb.xlsx", sheet: "abc", count: 8, columns: columns.filter(({ used }) => used) });

  assert.deepEqual(manifest.entities, [entity]);
  assert.deepEqual(entity.fields, [
    { name: "ma", title: "Mã", unique: true },
    { name: "ten_thiet_bi", title: "Tên thiết bị", required: true },
    { name: "loai", title: "Loại", type: "choice", choices: [{ value: "ban", title: "Bán" }, { value: "ban_2", title: "Bàn" }] },
    { name: "nam_san_xuat", title: "Năm sản xuất", type: "integer", plain: true },
  ]);
  assert.equal(entity.label, "ten_thiet_bi");
  assert.deepEqual(entity.rows_from, { sheet: "abc", file: "tb.xlsx", count: 8, columns: { ma: 1, ten_thiet_bi: 2, loai: 3, nam_san_xuat: 4 } });
});

test("dòng sai và dòng trùng được để lại kèm lý do", () => {
  const field = (name, title, type, more = {}) => ({ name, title, type, max_length: 200, required: false, unique: false, show_when: [], ...more });
  const entity = {
    fields: [
      field("ma", "Mã", "text", { required: true, unique: true }),
      field("so_luong", "Số lượng", "integer", { required: true, default: 1 }),
      field("nguoi_giu", "Người giữ", "person"),
      field("gap_doi", "Gấp đôi", "formula"),
    ],
  };
  const sheet = [[2, ["A1", 5]], [3, ["A2", null]], [4, ["A1", 7]], [5, [null, 3]], [6, ["A3", "nhiều"]]];

  const { rows, left } = startingRows(entity, { ma: 0, so_luong: 1 }, sheet);

  assert.deepEqual(rows, [{ ma: "A1", so_luong: 5 }, { ma: "A2" }]);
  assert.deepEqual(left, [
    { line: 4, problems: ["Mã: trùng với dòng 2"] },
    { line: 5, problems: ["Mã: chưa có giá trị"] },
    { line: 6, problems: ['Số lượng: "nhiều" không phải là số'] },
  ]);
});

test("ô xuất ra có kiểu của Excel, người và lựa chọn ghi bằng chữ", () => {
  const model = { entity: () => ({ nameOf: (row) => row.ten }) };
  const entity = {
    fields: [
      { name: "nam", title: "Năm", type: "integer", plain: true },
      { name: "gia", title: "Giá", type: "number", unit: "đồng" },
      { name: "loai", title: "Loại", type: "choice", choices: [{ value: "a", title: "Loại A" }] },
      { name: "nguoi", title: "Người", type: "person" },
      { name: "phong", title: "Phòng", type: "reference", entity: "phong" },
      { name: "giay_to", title: "Giấy tờ", type: "file" },
      { name: "luc", title: "Lúc", type: "datetime" },
      { name: "cac_phong", title: "Các phòng", type: "reference", entity: "phong", many: true },
    ],
  };
  const row = { nam: 2026, gia: 1500.5, loai: "a", nguoi: "x", nguoi_name: "Trần Minh Anh", phong: 1, phongRow: { ten: "Phòng 1" }, giay_to: [{ name: "a.pdf" }, { name: "b.pdf" }], luc: "2026-12-30T01:00:00+00:00", cac_phong: [1, 2], cac_phongRow: [{ ten: "Phòng 1" }, { ten: "Phòng 2" }], owner_name: "Lê Quốc Đạt", created_at: "2026-12-30T01:00:00+00:00" };

  const columns = sheetColumns(model, entity);
  assert.deepEqual(columns.map(({ title }) => title), ["Năm", "Giá (đồng)", "Loại", "Người", "Phòng", "Giấy tờ", "Lúc", "Các phòng", "Người tạo", "Lúc tạo"]);
  assert.deepEqual(columns.map(({ kind }) => kind), ["plain", "number", "text", "text", "text", "text", "datetime", "text", "text", "datetime"]);
  assert.deepEqual(columns.map(({ read }) => read(row)), [2026, 1500.5, "Loại A", "Trần Minh Anh", "Phòng 1", "a.pdf; b.pdf", "2026-12-30T08:00", "Phòng 1, Phòng 2", "Lê Quốc Đạt", "2026-12-30T08:00"]);
  assert.deepEqual(columns.map(({ read }) => read({ ...row, phongRow: null }))[4], "Không có quyền xem");
});

test("giá trị của ô hiện theo cách viết tiếng Việt", () => {
  assert.deepEqual([cellShown(1500.5), cellShown(2026, true), cellShown(true), cellShown("2026-12-30"), cellShown("2026-12-30T08:15"), cellShown(null)], ["1.500,5", "2026", "Có", "30/12/2026", "30/12/2026 08:15".replace(NBSP, " "), ""]);
});
