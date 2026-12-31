// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { WEB } from "./env.mjs";

const edit = await import(`${WEB}console/js/model/manifest.js`);
const forms = await import(`${WEB}console/js/model/publicform.js`);
const { forgetFlow } = await import(`${WEB}console/js/model/follow.js`);
const { placeOf } = await import(`${WEB}console/js/model/problems.js`);

function app() {
  const field = (name, title, more = {}) => ({ name, title, ...more });
  const flow = { states: [{ name: "moi", title: "Mới" }, { name: "xong", title: "Xong" }], actions: [{ name: "dong", title: "Đóng", from: ["moi"], to: "xong", by: [{ roles: ["a.b"] }], optional: ["cach_lam"] }] };
  const fields = [
    field("so", "Số", { type: "code", pattern: "A-{number:3}" }),
    field("noi_dung", "Nội dung", { required: true }),
    field("anh", "Ảnh", { type: "file" }),
    field("nguoi", "Người phụ trách", { type: "person" }),
    field("ghi_chu", "Ghi chú nội bộ"),
    field("cach_lam", "Cách làm"),
    field("sdt", "Số điện thoại", { viewers: ["a.b"] }),
    field("duyet", "Đồng ý", { type: "boolean", editors: ["a.b"] }),
    field("ly_do", "Lý do", { show_when: [{ field: "state", value: "xong" }] }),
  ];
  return { name: "a", roles: [{ name: "a.b", description: "B" }], entities: [{ name: "phieu", title: "Phiếu", fields, workflow: flow, access: [] }] };
}

test("mở biểu mẫu chọn sẵn các trường người gửi thường điền", () => {
  const manifest = app();
  const [entity] = manifest.entities;

  forms.openForm(entity);

  assert.deepEqual(entity.public, { title: "Gửi phiếu", fields: ["noi_dung", "anh", "sdt"], results: ["so", "state"] });
  assert.deepEqual(forms.askable(entity).map(({ name }) => name), ["noi_dung", "anh", "ghi_chu", "cach_lam", "sdt"]);
  assert.deepEqual(forms.answerable(entity).map(({ name }) => name), ["state", "due_at", "state_at", "so", "noi_dung", "ghi_chu", "cach_lam", "duyet", "ly_do"]);
  assert.equal(forms.pathOf(manifest, entity), "/apps/a/gui/phieu");
});

test("trường của biểu mẫu giữ thứ tự của bảng, bỏ hết trường tra cứu thì bỏ luôn mục", () => {
  const [entity] = app().entities;
  forms.openForm(entity);

  forms.chooseField(entity, "fields", "anh", false);
  forms.chooseField(entity, "fields", "cach_lam", true);
  forms.chooseField(entity, "fields", "anh", true);
  forms.chooseField(entity, "results", "so", false);
  forms.chooseField(entity, "results", "state", false);

  assert.deepEqual(entity.public, { title: "Gửi phiếu", fields: ["noi_dung", "anh", "cach_lam", "sdt"] });
  Object.assign(entity.public, { limit: 10, intro: " ", thanks: "" });
  forms.tidyForm(entity.public);
  assert.deepEqual(Object.keys(entity.public), ["title", "fields"]);
});

test("trường đã chọn mà nay không dùng được vẫn bỏ chọn được", () => {
  const [entity] = app().entities;
  forms.openForm(entity);
  entity.fields[2].editors = ["a.b"];

  assert.ok(forms.askable(entity).some(({ name }) => name === "anh"));
  forms.chooseField(entity, "fields", "anh", false);
  assert.ok(!forms.askable(entity).some(({ name }) => name === "anh"));
});

test("biểu mẫu đi theo khi trường đổi tên, bị xóa hoặc bỏ quy trình", () => {
  const manifest = app();
  const [entity] = manifest.entities;
  const fresh = new edit.Published(null);
  forms.openForm(entity);

  edit.retitleField(manifest, entity, fresh, entity.fields[1], "Câu hỏi");
  edit.dropField(manifest, entity, entity.fields[2]);
  assert.deepEqual([entity.public.fields, entity.public.results], [["cau_hoi", "sdt"], ["so", "state"]]);
  forgetFlow(manifest, entity);
  assert.deepEqual(entity.public.results, ["so"]);
  edit.putInside(manifest, entity, "khac");
  assert.equal(entity.public, undefined);
});

test("lỗi của biểu mẫu công khai mở đúng mục Màn hình", () => {
  const { entities } = app();
  const place = (path, message) => placeOf({ path: ["entities", 0, "public", ...path], message }, { entities });

  const { tab, entity, where, text } = place(["fields"], "Danh sách phải có ít nhất 1 phần tử.");
  assert.deepEqual([tab, entity, where, text], ["man-hinh", 0, "Biểu mẫu công khai của Phiếu", "Hãy chọn ít nhất một mục."]);
  assert.equal(place(["fields", 1], "Trường Số do hệ thống tính.").text, "Trường Số do hệ thống tính.");
});
