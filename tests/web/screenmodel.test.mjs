// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { beforeEach, test } from "node:test";
import { WEB } from "./env.mjs";

const edit = await import(`${WEB}console/js/model/manifest.js`);
const flows = await import(`${WEB}console/js/model/flows.js`);
const { forgetFlow, forgetValue } = await import(`${WEB}console/js/model/follow.js`);
const pages = await import(`${WEB}console/js/model/pages.js`);
const prints = await import(`${WEB}console/js/model/prints.js`);
const { placeOf } = await import(`${WEB}console/js/model/problems.js`);
const screens = await import(`${WEB}console/js/model/screens.js`);
const { shownText, storedText } = await import(`${WEB}console/js/model/words.js`);

const template = (name) => JSON.parse(readFileSync(new URL(`../../src/saigonos/stack/core/saigonos_core/templates/${name}.json`, import.meta.url), "utf8")).manifest;
const LEAVE = template("nghi-phep");
const LETTERS = template("van-ban");
let app;
let fresh;
const table = (name) => app.entities.find((entity) => entity.name === name);
const view = (name, of = "don_nghi") => table(of).views.find((item) => item.name === name);
const field = (of, name) => table(of).fields.find((item) => item.name === name);
const text = (value) => JSON.stringify(value);

function use(manifest) {
  app = edit.complete(structuredClone(manifest));
  fresh = new edit.Published(null);
}

beforeEach(() => use(LEAVE));

test("đổi tên trường thì màn hình, trang chủ và mẫu in đi theo", () => {
  edit.retitleField(app, table("don_nghi"), fresh, field("don_nghi", "tu_ngay"), "Nghỉ từ");
  edit.retitleField(app, table("don_nghi"), fresh, field("don_nghi", "so_ngay_nghi"), "Tổng ngày");
  edit.retitleField(app, table("ngay_phep_nam"), fresh, field("ngay_phep_nam", "con_lai"), "Dư");

  assert.equal(view("lich_nghi").date, "nghi_tu");
  assert.deepEqual(view("so_don_nghi").totals, ["tong_ngay"]);
  assert.deepEqual([view("ngay_nghi_theo_thang").split.field, view("ngay_nghi_theo_thang").field], ["nghi_tu", "tong_ngay"]);
  assert.deepEqual(view("theo_nguoi", "ngay_phep_nam").columns, ["du", "duoc_nghi", "da_nghi"]);
  assert.ok(!/tu_ngay|so_ngay_nghi/.test(text([app.home, table("don_nghi").prints, table("don_nghi").views])));
  assert.ok(text(table("don_nghi").prints).includes("từ ngày {nghi_tu} đến hết ngày {den_ngay}"));
  assert.ok(text(table("don_nghi").prints).includes("{created_at:ngay}"));
});

test("đổi tên bảng, màn hình, vai trò và trạng thái thì mọi nơi dùng đi theo", () => {
  edit.retitleEntity(app, fresh, table("don_nghi"), "Phiếu nghỉ");
  screens.retitleView(app, table("phieu_nghi"), null, view("lich_nghi", "phieu_nghi"), "Lịch vắng mặt");
  edit.describeRole(app, fresh, app.roles[2], "Ban giám đốc");
  flows.retitleState(app, table("phieu_nghi"), null, table("phieu_nghi").workflow.states[3], "Đã đồng ý");

  assert.deepEqual(app.menu.filter((item) => item.table).map((item) => `${item.table}:${item.view ?? ""}`), ["phieu_nghi:", "phieu_nghi:lich_vang_mat", "ngay_phep_nam:", "phieu_nghi:ngay_nghi_theo_thang"]);
  assert.equal(app.home[1].view, "lich_vang_mat");
  assert.deepEqual(view("lich_vang_mat", "phieu_nghi").where[0].value, ["cho_cap_1", "cho_cap_2", "da_dong_y"]);
  assert.ok(view("ngay_nghi_theo_thang", "phieu_nghi").roles.includes("nghi-phep.ban-giam-doc"));
  assert.ok(!/"don_nghi"|"dong_y"|"nghi-phep\.giam-doc"/.test(text([app.home, app.menu, app.entities.map((entity) => entity.views)])));
});

test("đổi chữ của lựa chọn chưa phát hành thì điều kiện so sánh với nó đi theo", () => {
  const kind = field("don_nghi", "loai_nghi");
  view("so_don_nghi").where = [{ field: "loai_nghi", value: ["phep_nam", "nghi_om"] }];

  edit.retitleChoice(kind, kind.choices[0], "Phép thường niên", null, { manifest: app, entity: table("don_nghi") });

  assert.deepEqual(view("so_don_nghi").where[0].value, ["phep_thuong_nien", "nghi_om"]);
  assert.equal(field("ngay_phep_nam", "da_nghi").rollup.where[0].value, "phep_thuong_nien");
});

test("bỏ trường thì chỗ không bắt buộc bỏ theo, chỗ bắt buộc để lại cho người soạn chọn", () => {
  edit.dropField(app, table("don_nghi"), field("don_nghi", "so_ngay_nghi"));
  edit.dropField(app, table("don_nghi"), field("don_nghi", "tu_ngay"));

  assert.ok(!("totals" in view("so_don_nghi")) && !("sort" in view("so_don_nghi")));
  assert.ok(!view("so_don_nghi").columns.includes("tu_ngay"));
  assert.equal(view("lich_nghi").date, "tu_ngay");
  const report = view("ngay_nghi_theo_thang");
  assert.deepEqual([report.split, report.take, report.field, report.date], [undefined, undefined, undefined, undefined]);
  const total = app.home.find((block) => block.title === "Ngày nghỉ tháng này");
  assert.deepEqual([total.take, total.field], [undefined, undefined]);
});

test("bỏ quy trình, bảng và vai trò thì trang chủ, menu và thẻ chỉ còn mục mở được", () => {
  delete table("don_nghi").workflow;
  forgetFlow(app, table("don_nghi"));

  assert.ok(!table("don_nghi").views.some((item) => item.name === "theo_buoc_xu_ly"));
  assert.ok(!text(table("don_nghi").views).includes('"state"'));
  assert.deepEqual(table("don_nghi").tabs.map((tab) => tab.parts), [["fields"], ["comments"], ["history"]]);
  assert.ok(!app.menu.some((item) => ["waiting", "watch"].includes(item.show)));

  edit.dropRole(app, app.roles[3]);
  assert.ok(!text([app.home, table("don_nghi").views]).includes("nhan-su"));
  edit.dropEntity(app, table("don_nghi"));
  assert.deepEqual(app.menu.map((item) => item.show ?? item.table), ["home", "ngay_phep_nam"]);
  assert.deepEqual(app.home.map((block) => block.title ?? block.kind), ["text", "Ngày phép của tôi"]);
});

test("bỏ một trạng thái thì bộ lọc chỉ còn các trạng thái khác", () => {
  forgetValue(app, table("don_nghi"), "state", "cho_cap_1");
  forgetValue(app, table("don_nghi"), "state", "dong_y");

  assert.equal(view("lich_nghi").where[0].value, "cho_cap_2");
  assert.ok(!("where" in view("ngay_nghi_theo_thang")));
  assert.ok(!("when" in table("don_nghi").prints[1]));
});

test("mỗi kiểu màn hình bắt đầu với phần hợp nhất của bảng", () => {
  const entity = table("don_nghi");
  delete entity.views;
  const made = screens.addView(entity, null, "calendar");

  assert.deepEqual(entity.views.map((item) => [item.name, item.kind]), [["danh_sach", undefined], ["lich", "calendar"]]);
  assert.deepEqual([made.date, made.until, made.by], ["tu_ngay", "den_ngay", { field: "state" }]);
  assert.deepEqual(screens.addView(entity, null, "board"), { name: "theo_trang_thai", title: "Theo trạng thái", kind: "board", by: { field: "state" } });
  const report = screens.addView(entity, null, "report");
  assert.deepEqual([report.by, report.split, report.date], [{ field: "state" }, { field: "tu_ngay", each: "month" }, "tu_ngay"]);
  assert.equal(screens.addView(entity, null, "gallery").image, "giay_to_kem_theo");
  assert.equal(screens.addView(entity, null, "calendar").title, "Lịch 2");
  assert.deepEqual(screens.VIEW_KINDS.filter((option) => !option.fits(table("ngay_phep_nam"))).map((option) => option.kind), ["board", "gallery"]);
});

test("đổi kiểu màn hình giữ phần dùng chung và bỏ phần của kiểu cũ", () => {
  const entity = table("don_nghi");
  const list = view("so_don_nghi");
  screens.rekindView(entity, list, "report");
  assert.deepEqual(Object.keys(list).sort(), ["by", "date", "kind", "name", "split", "title"]);
  screens.setTake(list, "sum", entity, {});
  assert.deepEqual([list.take, list.field], ["sum", "so_ngay_nghi"]);
  screens.setTake(list, "count", entity, {});
  assert.deepEqual([list.take, list.field], [undefined, undefined]);
  screens.setSide(list, "split", "loai_nghi", entity, {});
  assert.deepEqual(list.split, { field: "loai_nghi" });
  screens.rekindView(entity, list, "list");
  assert.ok(!("kind" in list) && !("split" in list) && !("date" in list));
});

test("trang chủ và menu: thêm khối, đổi bảng, tự xếp menu rồi thêm mục", () => {
  delete app.home;
  delete app.menu;
  assert.deepEqual(pages.defaultMenu(app).map((item) => item.show ?? item.table), ["waiting", "don_nghi", "ngay_phep_nam", "watch"]);
  app.menu = pages.defaultMenu(app);
  const block = pages.addBlock(app, "chart");
  assert.deepEqual([block.table, block.by], ["don_nghi", { field: "state" }]);
  assert.equal(app.menu[0].show, "home");
  pages.turnBlock(app, block, "ngay_phep_nam");
  assert.deepEqual(block, { kind: "chart", title: "", table: "ngay_phep_nam", by: { field: "owner" } });
  assert.deepEqual(pages.addBlock(app, "list").view, "so_don_nghi");
  const choices = pages.menuChoices(app).map((choice) => choice.title);
  assert.ok(choices.includes("Đơn nghỉ, màn hình Lịch nghỉ") && !choices.includes("Trang chủ"));
  assert.deepEqual(pages.placeFrom("don_nghi:lich_nghi"), { table: "don_nghi", view: "lich_nghi" });
  app.home.slice().forEach((item) => pages.dropBlock(app, item));
  assert.ok(!app.home && !app.menu.some((item) => item.show === "home"));
});

test("mẫu in bắt đầu từ các trường của bảng, tên trường hiện bằng tiếng Việt", () => {
  use(LETTERS);
  const entity = table("van_ban_di");
  delete entity.prints;
  const form = prints.addPrint(app, entity, null, "form");
  const operands = prints.printable(app, entity, {});

  assert.deepEqual(form.blocks.map((block) => block.kind), ["head", "title", "text", "signs"]);
  assert.deepEqual([form.name, form.blocks[0].number, form.blocks[1].text], ["phieu_van_ban_di", "Số: {so}", "PHIẾU VĂN BẢN ĐI"]);
  const stored = "Ngày {created_at:ngay}, {so_ban:chu} bản, trả lời {tra_loi.so_ky_hieu}";
  const shown = "Ngày [Lúc tạo, chỉ ngày], [Số lượng bản, bằng chữ] bản, trả lời [Trả lời văn bản đến.Số, ký hiệu]";
  assert.equal(shownText(stored, operands), shown);
  assert.equal(storedText(shown, operands), stored);
  const letter = prints.addPrint(app, entity, null, "letter");
  assert.equal(letter.title, "Đơn văn bản đi");
  assert.equal(prints.addPrint(app, entity, null, "form").title, "Phiếu văn bản đi 2");
  prints.retitlePrint(entity, null, letter, "Tờ trình ký");
  assert.equal(letter.name, "to_trinh_ky");
});

test("chỗ sai của màn hình, mẫu in, trang chủ và menu dẫn tới đúng mục", () => {
  const at = (path, message = "x") => {
    const { tab, area, step, where } = placeOf({ path, message }, app);
    return [tab, area ?? null, step && `${step.part}-${step.index}`, where];
  };
  assert.deepEqual(at(["entities", 0, "views", 1, "date"]), ["man-hinh", null, "views-1", "Màn hình của Đơn nghỉ, Lịch nghỉ"]);
  assert.deepEqual(at(["entities", 0, "tabs", 2, "parts", 0]), ["man-hinh", null, "tabs-2", "Trang chi tiết của Đơn nghỉ, Quá trình"]);
  assert.deepEqual(at(["entities", 0, "prints", 1, "blocks", 2, "text"]), ["mau-in", null, "prints-1", "Mẫu in của Đơn nghỉ, Giấy nghỉ phép"]);
  assert.deepEqual(at(["home", 4, "by"]), ["man-hinh", "home", "home-4", "Trang chủ, Ngày nghỉ theo tháng"]);
  assert.deepEqual(at(["menu", 2, "table"]), ["man-hinh", "look", null, "Menu"]);
  assert.equal(placeOf({ path: ["home", 1, "title"], message: "Giá trị không được để trống" }, app).text, "Hãy nhập tên.");
});
