// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { beforeEach, test } from "node:test";
import { WEB } from "./env.mjs";

const edit = await import(`${WEB}console/js/model/manifest.js`);
const flows = await import(`${WEB}console/js/model/flows.js`);
const { flowMap, wrapped } = await import(`${WEB}console/js/model/flowmap.js`);
const { operandsOf } = await import(`${WEB}console/js/model/formula.js`);
const { placeOf } = await import(`${WEB}console/js/model/problems.js`);

const LEAVE = JSON.parse(readFileSync(new URL("../integration/apps/don-nghi/saigonos-app.json", import.meta.url), "utf8"));
const [STAFF, HEAD, HR] = LEAVE.roles.map((role) => role.name);
const FIRST = { roles: [HEAD], unit: true };
const SECOND = { roles: [HR] };
let app;
let fresh;
let table;
const flow = () => table.workflow;
const names = (items) => items.map((item) => item.name);

beforeEach(() => {
  app = edit.complete(structuredClone(LEAVE));
  fresh = new edit.Published(null);
  [table] = app.entities;
});

test("mẫu duyệt hai cấp chỉ cần cấp hai khi vượt mức", () => {
  flows.startFlow(app, table, "two", { first: FIRST, second: SECOND, limit: { field: "so_ngay", value: 3 } });

  assert.deepEqual(flow().states.map((state) => state.title), ["Đang soạn", "Chờ trưởng phòng duyệt", "Chờ phòng Nhân sự duyệt", "Đồng ý", "Từ chối", "Đã hủy"]);
  const [approve, forward] = ["duyet", "trinh"].map((name) => flow().actions.find((action) => action.name === name));
  assert.deepEqual([approve.to, approve.when], ["dong_y", [{ field: "so_ngay", op: "<=", value: 3 }]]);
  assert.deepEqual([forward.to, forward.when], ["cho_cap_2", [{ field: "so_ngay", op: ">", value: 3 }]]);
  assert.equal(table.comments, true);
  assert.equal(flows.doerText(app, table, approve), "Trưởng phòng cùng đơn vị với người tạo");
});

test("mẫu tiếp nhận thêm trường Người xử lý mà chỉ bộ phận tiếp nhận sửa được", () => {
  flows.startFlow(app, table, "handle", { first: SECOND });

  const field = table.fields.at(-1);
  assert.deepEqual([field.name, field.type, field.editors], ["nguoi_xu_ly", "person", [HR]]);
  assert.deepEqual(flow().actions.find((action) => action.name === "hoan_thanh").by, [{ person: "nguoi_xu_ly" }]);
  flows.startFlow(app, table, "handle", { first: SECOND });
  assert.equal(table.fields.filter((item) => item.title === "Người xử lý").length, 1);
});

test("đổi tên trạng thái chưa phát hành thì hành động, điều kiện, mã và số liệu đi theo", () => {
  flows.startFlow(app, table, "one", { first: FIRST });
  const [, days] = app.entities;
  days.fields.find((field) => field.name === "da_nghi").rollup.where = [{ field: "state", value: "dong_y" }];
  table.fields.push({ name: "so_qd", title: "Số quyết định", type: "code", pattern: "QD-{number:3}", at: "dong_y" });
  table.rules[0].when = [{ field: "state", op: "!=", value: "dong_y" }];

  flows.retitleState(app, table, null, flows.stateOf(flow(), "dong_y"), "Đã được duyệt");

  assert.equal(flow().actions.find((action) => action.name === "duyet").to, "da_duoc_duyet");
  assert.deepEqual([days.fields.find((field) => field.name === "da_nghi").rollup.where[0].value, table.fields.at(-1).at, table.rules[0].when[0].value], ["da_duoc_duyet", "da_duoc_duyet", "da_duoc_duyet"]);
});

test("trạng thái đã phát hành giữ tên lưu, bỏ đi thì phải chọn trạng thái thay thế", () => {
  flows.startFlow(app, table, "one", { first: FIRST });
  const live = structuredClone(flow());
  flows.retitleState(app, table, live, flows.stateOf(flow(), "cho_duyet"), "Chờ xem xét");
  assert.equal(flow().states[1].name, "cho_duyet");

  flows.dropState(table, flows.stateOf(flow(), "tu_choi"));
  assert.deepEqual(names(flow().actions), ["gui", "duyet", "tra_lai", "thu_hoi", "huy", "mo_lai"]);
  assert.deepEqual(flows.droppedStates(flow(), live).map((state) => [state.name, state.moved]), [["tu_choi", ""]]);
  flows.replaceState(flow(), "tu_choi", "da_huy");
  assert.deepEqual([flows.droppedStates(flow(), live)[0].moved, flow().states.at(-1).replaces], ["da_huy", ["tu_choi"]]);
  assert.notEqual(flows.addState(table, live, "Từ chối").name, "tu_choi");
});

test("xóa trường, xóa vai trò thì quy trình không còn nhắc tới", () => {
  flows.startFlow(app, table, "handle", { first: SECOND });
  flow().actions[0].fields.push("ban_giao");
  flow().states[1].deadline = { field: "den_ngay", remind: 4 };

  edit.dropField(app, table, table.fields.find((field) => field.name === "ban_giao"));
  edit.dropField(app, table, table.fields.find((field) => field.name === "den_ngay"));
  edit.dropField(app, table, table.fields.find((field) => field.name === "nguoi_xu_ly"));
  edit.dropRole(app, app.roles.find((role) => role.name === HR));

  assert.deepEqual(flow().actions.map((action) => [action.fields ?? [], action.by]), [[[], []], [[], []], [[], []], [[], []], [[], [{ own: true }]]]);
  assert.equal(flow().states[1].deadline, undefined);
});

test("đổi tên vai trò và trường thì người được bấm và điều kiện đi theo", () => {
  flows.startFlow(app, table, "two", { first: { person: "nguoi_duyet" }, second: SECOND, limit: { field: "so_ngay", value: 3 } });
  edit.describeRole(app, fresh, app.roles.find((role) => role.name === HR), "Ban giám đốc");
  edit.retitleField(app, table, fresh, table.fields.find((field) => field.name === "nguoi_duyet"), "Cấp trên");
  edit.retitleField(app, table, fresh, table.fields.find((field) => field.name === "so_ngay"), "Tổng ngày");

  const [approve, forward, last] = ["duyet", "trinh", "duyet_lan_2"].map((name) => flow().actions.find((action) => action.name === name));
  assert.deepEqual([approve.by, last.by, forward.when[0].field], [[{ person: "cap_tren" }], [{ roles: ["don-nghi.ban-giam-doc"] }], "tong_ngay"]);
});

test("hành động khi quá hạn đi theo tên mới và bị bỏ cùng hành động", () => {
  flows.startFlow(app, table, "one", { first: FIRST });
  const auto = flows.addAction(table, null, "Tự đồng ý");
  flow().states[1].deadline = { after: 2, then: auto.name };
  flows.retitleAction(table, null, auto, "Tự duyệt");
  assert.equal(flow().states[1].deadline.then, "tu_duyet");
  flows.dropAction(table, auto);
  assert.deepEqual(flow().states[1].deadline, { after: 2 });
});

test("trạng thái dùng được trong điều kiện và công thức", () => {
  flows.startFlow(app, table, "one", { first: FIRST });
  const [state] = operandsOf(app, table);

  assert.deepEqual([state.name, state.title, state.field.choices.length], ["state", "Trạng thái", 5]);
  assert.ok(!operandsOf(app, app.entities[1]).some((item) => item.name === "state"));
});

test("hình vẽ xếp trạng thái theo thứ tự xử lý, chữ không đè lên ô", () => {
  flows.startFlow(app, table, "two", { first: FIRST, second: SECOND, limit: { field: "so_ngay", value: 3 } });
  const { nodes, edges } = flowMap(flow());
  const at = Object.fromEntries(nodes.map((node) => [node.state.name, [node.column, node.row]]));

  assert.deepEqual(at, { soan: [0, 0], cho_cap_1: [1, 0], cho_cap_2: [2, 0], dong_y: [3, 0], tu_choi: [3, 1], da_huy: [1, 1] });
  const inside = ({ x, y }) => nodes.some((node) => x > node.x && x < node.x + 136 && y > node.y && y < node.y + 52);
  assert.ok(!edges.flatMap((edge) => edge.labels).some(inside));
  assert.deepEqual(wrapped("Duyệt và trình cấp trên"), ["Duyệt và trình", "cấp trên"]);
});

test("quy trình nhiều bước vẽ hẹp lại để nằm trong khung", () => {
  flows.startFlow(app, table, "two", { first: FIRST, second: SECOND });
  const roomy = flowMap(flow()).width;
  flow().states.push({ name: "da_chi", title: "Đã chi tiền" });
  flow().actions.push({ name: "chi", title: "Chi tiền", from: ["dong_y"], to: "da_chi", by: [SECOND] });
  const { nodes, edges, width } = flowMap(flow());

  assert.deepEqual([roomy, width], [848, 912]);
  assert.equal(new Set(nodes.map((node) => node.size.width)).size, 1);
  const labels = edges.flatMap((edge) => edge.labels.flatMap((label) => label.lines));
  assert.ok(labels.every((line) => line.length <= 8), labels.join(" | "));
});

test("lỗi của quy trình mở đúng trạng thái hoặc hành động", () => {
  flows.startFlow(app, table, "one", { first: FIRST });
  const place = placeOf({ path: ["entities", 0, "workflow", "actions", 1, "by", 0, "roles"], message: "x" }, app);

  assert.deepEqual([place.tab, place.entity, place.step, place.where], ["quy-trinh", 0, { part: "actions", index: 1 }, "Quy trình của Đơn nghỉ, hành động Duyệt"]);
  assert.equal(placeOf({ path: ["entities", 0, "workflow", "states"], message: "Sai." }, app).step, null);
  assert.ok(STAFF);
});
