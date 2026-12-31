// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { beforeEach, test } from "node:test";
import { WEB } from "./env.mjs";

const edit = await import(`${WEB}console/js/model/manifest.js`);
const { bracketed, operandsOf, shownFormula, storedFormula } = await import(`${WEB}console/js/model/formula.js`);
const { firstPair, renameField, sourcesOf } = await import(`${WEB}console/js/model/places.js`);
const { placeOf } = await import(`${WEB}console/js/model/problems.js`);
const { kindOf } = await import(`${WEB}console/js/model/types.js`);

const SHOP = JSON.parse(readFileSync(new URL("../integration/apps/mua-sam/saigonos-app.json", import.meta.url), "utf8"));
let app;
let fresh;
const table = (name) => app.entities.find((entity) => entity.name === name);
const column = (entity, name) => table(entity).fields.find((field) => field.name === name);

beforeEach(() => {
  app = edit.complete(structuredClone(SHOP));
  fresh = new edit.Published(null);
});

test("công thức hiện bằng tên tiếng Việt và lưu bằng tên cột", () => {
  const line = table("dong_hang");
  const operands = operandsOf(app, line, { except: column("dong_hang", "thanh_tien") });
  const stored = 'IF(so_luong > 10, mat_hang.don_gia * 0.9, don_gia) & " so_luong"';
  const shown = 'IF([Số lượng] > 10, [Mặt hàng.Đơn giá] * 0.9, [Đơn giá]) & " so_luong"';

  assert.equal(shownFormula(stored, operands), shown);
  assert.equal(storedFormula(shown, operands), stored);
  assert.equal(storedFormula("[số  LƯỢNG] * [Không có]", operands), "so_luong * [Không có]");
  assert.ok(!operands.some((item) => item.name === "thanh_tien"));
});

test("tên trường gõ không có ngoặc được nhận, tên dài xét trước", () => {
  const operands = [{ title: "Số lượng" }, { title: "Số lượng đặt" }, { title: "Giá" }];

  assert.equal(bracketed('số lượng đặt * giá + 1 & "Giá"', operands), '[số lượng đặt] * [giá] + 1 & "Giá"');
  assert.equal(bracketed("[Số lượng] * Giảm giá", operands), "[Số lượng] * Giảm [giá]");
  assert.equal(bracketed("Đánh giáo", operands), "Đánh giáo");
});

test("hai trường trùng tên được phân biệt trong công thức", () => {
  const line = table("dong_hang");
  line.fields.push({ name: "so_luong_2", title: "Số lượng", type: "integer" });

  const titles = operandsOf(app, line, { links: false }).map((item) => item.title);

  assert.deepEqual(titles.filter((title) => title.startsWith("Số lượng")), ["Số lượng (so_luong)", "Số lượng (so_luong_2)"]);
});

test("đổi tên trường chưa phát hành thì công thức, điều kiện và quy tắc đi theo", () => {
  edit.retitleField(app, table("mat_hang"), fresh, column("mat_hang", "don_gia"), "Giá bán");
  edit.retitleField(app, table("dong_hang"), fresh, column("dong_hang", "so_luong"), "Số đặt");
  edit.retitleField(app, table("dong_hang"), fresh, column("dong_hang", "mat_hang"), "Hàng");
  edit.retitleField(app, table("dat_phong"), fresh, column("dat_phong", "bat_dau"), "Từ lúc");
  edit.retitleField(app, table("phong"), fresh, column("phong", "suc_chua"), "Số chỗ");
  edit.retitleField(app, table("de_nghi"), fresh, column("de_nghi", "trang_thai"), "Tình trạng");

  assert.equal(column("dong_hang", "don_gia").formula, "hang.gia_ban");
  assert.equal(column("dong_hang", "thanh_tien").formula, "so_dat * don_gia");
  assert.deepEqual([column("mat_hang", "da_dat").rollup.link, column("mat_hang", "da_dat").rollup.field], ["hang", "so_dat"]);
  assert.deepEqual([table("dat_phong").rules[0].start, table("dat_phong").rules[1].check[0].other], ["tu_luc", "phong.so_cho"]);
  assert.equal(column("de_nghi", "ly_do").show_when[0].field, "tinh_trang");
  assert.equal(column("dat_phong", "tom_tat").formula, 'phong.ten & " lúc " & tu_luc');
});

test("đổi tên bảng thì bảng con và số liệu lấy từ bảng đó đi theo", () => {
  edit.retitleEntity(app, fresh, table("de_nghi"), "Phiếu mua");
  edit.retitleEntity(app, fresh, table("dong_hang"), "Chi tiết");

  assert.equal(table("chi_tiet").part_of, "phieu_mua");
  assert.deepEqual([column("phieu_mua", "tong_tien").rollup.table, column("mat_hang", "da_dat").rollup.table], ["chi_tiet", "chi_tiet"]);
});

test("đổi tên trường cùng tên ở bảng khác không bị ảnh hưởng", () => {
  renameField(app, table("dong_hang"), column("dong_hang", "don_gia"), "gia");

  assert.deepEqual([column("dong_hang", "gia").formula, column("dong_hang", "thanh_tien").formula], ["mat_hang.don_gia", "so_luong * gia"]);
});

test("bảng con không có quyền riêng, xóa bảng cha thì xóa luôn bảng con", () => {
  const [order, line] = [table("de_nghi"), table("dong_hang")];

  assert.deepEqual([edit.mayHold(app, order), edit.mayHold(app, line).map((item) => item.name)], [[], ["de_nghi", "mat_hang", "phong", "dat_phong"]]);
  edit.putInside(app, line, "");
  assert.deepEqual([line.part_of, line.access.map((rule) => rule.allow.length)], [undefined, [4, 1]]);
  edit.putInside(app, line, "de_nghi");
  assert.deepEqual([line.part_of, line.access], ["de_nghi", []]);
  edit.dropEntity(app, order);
  assert.deepEqual(app.entities.map((item) => item.name), ["mat_hang", "phong", "dat_phong"]);
  assert.ok(!table("mat_hang").fields.some((field) => field.rollup));
});

test("trường mới của mỗi kiểu có sẵn tùy chọn hợp lý", () => {
  const order = table("de_nghi");
  const add = (type) => edit.addField(app, order, fresh, type);

  assert.equal(add("code").pattern, "DNM-{year}-{number:4}");
  assert.deepEqual(add("rollup").rollup, { table: "dong_hang", take: "count" });
  assert.deepEqual([add("formula").formula, add("multi_choice").choices, add("time").type], ["", [], "time"]);
  assert.deepEqual(sourcesOf(app, table("mat_hang")).filter((item) => !item.matched).map(({ table: name, link }) => [name, link]), [["dong_hang", "mat_hang"]]);
});

test("số liệu lấy từ bảng không liên kết ghép theo người và theo năm", () => {
  const [order, item] = [table("de_nghi"), table("mat_hang")];
  item.fields.push({ name: "nguoi", title: "Người", type: "person" }, { name: "nam", title: "Năm", type: "integer" });
  order.fields.push({ name: "nam", title: "Năm", type: "formula", formula: "YEAR(ngay)" });
  const source = sourcesOf(app, item).find((found) => found.matched && found.table === "de_nghi");

  const rollup = edit.sourceIn(item, source);
  assert.deepEqual(rollup, { table: "de_nghi", match: [{ field: "nam", to: "nam" }], take: "count" });
  rollup.match.push(firstPair(item, order, {}, rollup.match));
  item.fields.push({ name: "so_don", title: "Số đơn", type: "rollup", rollup });
  edit.retitleField(app, order, fresh, order.fields.at(-1), "Năm đề nghị");
  assert.deepEqual(rollup.match, [{ field: "nam", to: "nam_de_nghi" }, { field: "nguoi", to: "owner" }]);
  assert.ok(!sourcesOf(app, order).some((found) => found.table === "de_nghi"));
});

test("đổi kiểu giữ các tùy chọn còn hợp với kiểu mới", () => {
  const status = column("de_nghi", "trang_thai");
  edit.retypeField(app, table("de_nghi"), status, "multi_choice");

  assert.deepEqual([status.type, status.choices.length, status.required, status.default], ["multi_choice", 3, true, undefined]);
  edit.retypeField(app, table("de_nghi"), status, "formula");
  assert.deepEqual(status, { name: "trang_thai", title: "Trạng thái", type: "formula", formula: "" });
});

test("lựa chọn đã phát hành khi bỏ thì chọn được giá trị thay, khi lấy lại thì như cũ", () => {
  const live = structuredClone(column("de_nghi", "trang_thai"));
  const status = column("de_nghi", "trang_thai");
  const [first, approved] = status.choices;
  edit.dropChoice(status, approved);
  const again = edit.addChoice(status, "Đã duyệt", live);

  assert.equal(again.value, "da_duyet");
  assert.deepEqual(edit.droppedChoices(status, live).map(({ value, moved }) => [value, moved]), [["duyet", ""]]);
  edit.replaceChoice(status, "duyet", "soan");
  assert.deepEqual([first.replaces, edit.droppedChoices(status, live)[0].moved], [["duyet"], "soan"]);
  edit.restoreChoice(status, live.choices[1]);
  assert.deepEqual([first.replaces, status.choices.at(-1)], [undefined, { value: "duyet", title: "Đã duyệt", color: "green" }]);
});

test("quy tắc mới được đặt tên theo câu báo, quy tắc đã phát hành giữ tên", () => {
  const goods = table("mat_hang");
  const live = new edit.Published({ version: "1.0.0", manifest: structuredClone(app) });
  const rule = edit.addRule(goods, "check");
  edit.sayRule(goods, live, rule, "Giá phải lớn hơn 0.");
  edit.sayRule(goods, live, goods.rules[0], "Hết hàng.");

  assert.deepEqual([rule.name, rule.check], ["gia_phai_lon_hon_0", [{ field: "", op: "filled" }]]);
  assert.deepEqual([goods.rules[0].name, goods.rules[0].message], ["du_hang", "Hết hàng."]);
  goods.rules.slice().forEach((item) => edit.dropRule(goods, item));
  assert.equal(goods.rules, undefined);
});

test("lỗi của quy tắc và công thức chỉ đúng chỗ, bằng lời dễ hiểu", () => {
  const place = (path, message = "x") => {
    const { entity, field, rule, where, text } = placeOf({ path, message }, app);
    return [entity, field, rule, where, text];
  };

  assert.deepEqual(place(["entities", 0, "rules", 1, "message"]), [0, null, 1, "Bảng Đề nghị mua sắm, quy tắc 2", "Hãy nhập câu báo khi dòng không đạt."]);
  assert.deepEqual(place(["entities", 1, "fields", 3, "formula"], "Giá trị không được để trống, không có…"), [1, 3, null, "Bảng Dòng hàng, trường Thành tiền", "Hãy nhập công thức."]);
  assert.equal(place(["entities", 1, "fields", 3, "formula"], "Công thức chưa viết xong.").at(-1), "Công thức chưa viết xong.");
  assert.equal(place(["entities", 0, "rules", 0, "check", 0], "Điều kiện filled, empty không cần giá trị. Các phép…").at(-1), "Hãy nhập giá trị để so sánh.");
});

test("loại giá trị của trường tính lấy từ lõi", () => {
  const kinds = { "dat_phong.tom_tat": "text" };

  assert.equal(kindOf(table("dat_phong"), column("dat_phong", "tom_tat"), kinds), "text");
  assert.deepEqual([kindOf(table("de_nghi"), column("de_nghi", "so_dong"), {}), kindOf(table("de_nghi"), column("de_nghi", "nhan"), {})], ["number", "list"]);
});

test("trang soạn báo rõ khi vai trò được chọn đã bị xóa, giữ nguyên câu báo lộ giá trị", () => {
  const manifest = { entities: [{ title: "Nhân viên", fields: [{ title: "Lương" }] }] };
  const leak = "Trường Thưởng lấy giá trị từ trường Lương mà chỉ một số vai trò được xem.";
  const text = (path, message) => placeOf({ path: ["entities", 0, "fields", 0, "viewers", ...path], message }, manifest).text;

  assert.equal(text([0], 'Role "nhan-su.cu" chưa được khai báo trong roles của ứng dụng.'), "Vai trò đã chọn không còn nữa. Hãy chọn vai trò khác.");
  assert.equal(text([], leak), leak);
});
