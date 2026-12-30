// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { beforeEach, test } from "node:test";
import { WEB } from "./env.mjs";

const edit = await import(`${WEB}console/js/model/manifest.js`);
const { shownText, storedText } = await import(`${WEB}console/js/model/words.js`);
const auto = await import(`${WEB}console/js/model/automations.js`);
const { retitleState, dropState } = await import(`${WEB}console/js/model/flows.js`);
const { renameField } = await import(`${WEB}console/js/model/places.js`);
const { operandsOf } = await import(`${WEB}console/js/model/formula.js`);
const { placeOf } = await import(`${WEB}console/js/model/problems.js`);
const { fits, reasonOf } = await import(`${WEB}console/js/model/runs.js`);

const LOANS = JSON.parse(readFileSync(new URL("../automations.json", import.meta.url), "utf8"));
const ROLES = Object.entries(LOANS.roles).map(([name, description]) => ({ name, description }));
const [MANAGER, , STAFF] = ROLES.map((role) => role.name);
let app;
let item;
let loan;
let log;

beforeEach(() => {
  app = edit.complete(structuredClone({ name: LOANS.app, title: LOANS.title, version: "1.0.0", roles: ROLES, entities: LOANS.entities }));
  [item, loan, log] = app.entities;
});
const told = (entity, name) => auto.sentence(app, entity, entity.automations.find((other) => other.name === name));

test("câu tóm tắt đọc được bằng tên bảng, trường, vai trò và trạng thái", () => {
  assert.equal(told(item, "bao_hong"), "Khi Tình trạng đổi: gửi thông báo tới Quản lý, Người ghi ở Người giữ, nhóm Telegram, rồi thêm dòng vào bảng Nhật ký.");
  assert.equal(told(loan, "da_nhan"), "Khi thêm dòng: gửi thông báo tới Người tạo, Email ở Email, Thủ kho cùng đơn vị với người tạo.");
  assert.equal(told(loan, "dang_muon"), "Khi tới trạng thái Đang mượn: đổi Tình trạng, Người giữ của Đồ dùng.");
  assert.equal(told(loan, "giao_ngay"), "Khi thêm dòng: chọn Giao đồ.");
  assert.equal(told(loan, "nhac"), "Trước 1 ngày so với Hạn trả, lúc 00:00: gửi thông báo tới Người tạo.");
  Object.assign(loan.automations.at(-1).on, { every: "week", on_day: 1, at: "08:30" });
  assert.match(told(loan, "tong_hop"), /^Mỗi thứ Hai lúc 08:30: /);
  Object.assign(loan.automations.at(-1).on, { every: "month", on_day: 31 });
  assert.match(told(loan, "tong_hop"), /^Ngày cuối mỗi tháng lúc 08:30: /);
});

test("bản khai báo đã cài đặt có đủ thuộc tính trống vẫn đọc ra đúng người nhận", () => {
  const blank = { own: false, roles: [], unit: false, person: null, email: null };
  const given = (to) => auto.valueOfReceiver({ ...blank, ...to });
  assert.deepEqual([given({ own: true }), given({ roles: [MANAGER] }), given({ roles: [MANAGER], unit: true }), given({ person: "giu" }), given({ email: "email" })], ["own", `role:${MANAGER}`, `unit:${MANAGER}`, "person:giu", "email:email"]);
  for (const value of ["own", `role:${MANAGER}`, `unit:${MANAGER}`, "person:giu", "email:email"]) {
    assert.equal(auto.valueOfReceiver(auto.receiverFrom(value)), value);
  }
});

test("việc mới có sẵn người nhận, tên không dấu và không trùng tên đã phát hành", () => {
  const live = structuredClone(loan);
  const added = auto.addAutomation(app, loan, live, "state");
  assert.deepEqual([added.name, added.on, added.do], ["viec", { event: "state", states: ["da_tra"] }, [{ kind: "notify", to: [{ roles: [MANAGER] }], title: "" }]]);
  auto.retitleAutomation(loan, live, added, "Nhắc");
  assert.equal(added.name, "nhac_2");
  const [old] = loan.automations;
  auto.retitleAutomation(loan, live, old, "Tên khác");
  assert.deepEqual([old.name, old.title], ["da_nhan", "Tên khác"]);
  log.automations.slice().forEach((other) => auto.dropAutomation(log, other));
  assert.equal("automations" in log, false);
});

test("thêm dòng vào bảng khác thì điền sẵn trường bắt buộc và liên kết về dòng này", () => {
  assert.deepEqual(auto.startValues(app, item, loan), [
    { field: "do_dung", row: true },
    { field: "han_tra", value: "today" },
  ]);
  assert.deepEqual(auto.startValues(app, loan, log), [{ field: "noi_dung", value: "" }]);
  assert.deepEqual(auto.firstGiven(app, loan, log.fields.find((field) => field.name === "do_dung")), { copy: "do_dung" });
});

test("chữ trong thông báo hiện bằng tên trường và lưu bằng tên không dấu", () => {
  const operands = operandsOf(app, loan);
  const shown = "Phiếu [Số] mượn [Đồ dùng.Tên], xem [Ghi chú cũ]";
  const stored = "Phiếu {so} mượn {do_dung.ten}, xem [Ghi chú cũ]";
  assert.equal(storedText(shown, operands), stored);
  assert.equal(shownText(stored, operands), shown);
  assert.equal(storedText("[ số ]", operands), "{so}");
});

test("đổi tên hoặc bỏ trường, trạng thái thì việc tự động đi theo", () => {
  renameField(app, item, item.fields[0], "ten_goi");
  assert.equal(item.automations[0].do[0].title, "{ten_goi} đang hỏng");
  assert.equal(item.automations[0].do[1].values[1].formula, '"Hỏng: " & ten_goi');

  retitleState(app, loan, null, loan.workflow.states[1], "Đã giao");
  assert.deepEqual(loan.automations.find((other) => other.name === "dang_muon").on.states, ["da_giao"]);
  assert.equal(loan.automations.find((other) => other.name === "nhac").when[0].value, "da_giao");

  edit.dropField(app, item, item.fields.find((field) => field.name === "giu"));
  assert.deepEqual(item.automations[0].do[0].to, [{ roles: [MANAGER] }]);
  assert.deepEqual(loan.automations.find((other) => other.name === "dang_muon").do[0].values.map((given) => given.field), ["tinh_trang"]);
  dropState(loan, loan.workflow.states[2]);
  assert.deepEqual(loan.automations.find((other) => other.name === "da_tra").on.states, []);
});

test("lỗi của việc tự động dẫn tới đúng mục", () => {
  const { tab, entity, step, where, text } = placeOf({ path: ["entities", 1, "automations", 0, "do", 0, "title"], message: "Loại notify cần có title." }, app);
  assert.deepEqual([tab, entity, step, where, text], ["tu-dong", 1, { part: "automations", index: 0 }, "Tự động hóa của Phiếu mượn, Báo đã nhận phiếu", "Hãy nhập tiêu đề."]);
});

test("nhật ký viết lỗi bằng tên bảng và tên trường", () => {
  const reason = (code, error, table = "phieu", automation = "da_nhan") => reasonOf(app.entities, { table, automation, code, error });
  assert.equal(reason("23502", 'null value in column "han_tra" of relation "phieu" violates not-null constraint'), "Hạn trả: hãy nhập giá trị.");
  assert.equal(reason("23502", 'null value in column "noi_dung" of relation "nhat_ky" violates not-null constraint'), "Nhật ký, nội dung: hãy nhập giá trị.");
  assert.equal(reason("PT422", "Thiếu giá."), "Thiếu giá.");
  assert.equal(reason("42883", "function muon_do.run_phieu_cu(bigint, bigint) does not exist", "phieu", "cu"), "Tự động hóa này không còn trong bản đang dùng.");
  assert.equal(reason("22012", "division by zero"), "division by zero");
  const bare = [{ name: "kho", title: "Kho", fields: [{ name: "ten", title: "Tên" }] }];
  assert.equal(reasonOf(bare, { table: "kho", automation: "cu", code: "42883", error: "x" }), "Tự động hóa này không còn trong bản đang dùng.");
  assert.equal(reasonOf(bare, { table: "kho", automation: "cu", code: "23514", error: 'violates check constraint "kho_ten_text"' }), "Tên: giá trị trống hoặc dài hơn mức cho phép.");
  assert.deepEqual([fits("Phiếu mượn"), fits("Phiếu đề nghị mua sắm tài sản cố định")], ["nowrap", "wrap"]);
});
