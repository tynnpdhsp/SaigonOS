// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";
import { WEB } from "./env.mjs";

const { Editor } = await import(`${WEB}console/js/model/editor.js`);
const { placeOf } = await import(`${WEB}console/js/model/problems.js`);

const DRAFT = {
  id: 4,
  revision: 1,
  manifest: { name: "nghi-phep", title: "Nghỉ phép", roles: [], entities: [{ name: "don", title: "Đơn", fields: [{ name: "ten", title: "" }] }] },
  template: null,
  problems: [],
  updated_at: "2026-12-30T02:00:00Z",
  published: null,
};
let sent;
let answer;
let editor;

beforeEach(() => {
  sent = [];
  answer = async (id, change) => ({ revision: change.revision + 1, updated_at: "2026-12-30T02:01:00Z", problems: [] });
  editor = new Editor(structuredClone(DRAFT), (id, change) => {
    sent.push([id, change.revision, change.manifest.title]);
    return answer(id, change);
  });
});

const retitle = (title, key = null) => editor.change((manifest) => (manifest.title = title), key);

test("lưu bản mới nhất, mỗi lần với số bản vừa nhận", async () => {
  retitle("Phép");
  retitle("Phép năm");
  assert.equal(await editor.flush(), true);
  retitle("Phép ốm");
  await editor.flush();

  assert.deepEqual(sent, [[4, 1, "Phép năm"], [4, 2, "Phép ốm"]]);
  assert.deepEqual([editor.state, editor.revision], ["saved", 3]);
});

test("sửa trong lúc đang lưu thì lưu thêm lần nữa", async () => {
  retitle("Một");
  answer = async (id, change) => {
    if (sent.length === 1) {
      retitle("Hai");
    }
    return { revision: change.revision + 1, updated_at: "", problems: [{ path: ["title"], message: `lần ${sent.length}` }] };
  };
  await editor.flush();

  assert.deepEqual(sent.map(([, revision, title]) => [revision, title]), [[1, "Một"], [2, "Hai"]]);
  assert.equal(editor.problemAt("title").message, "lần 2");
});

test("người khác lưu trước thì ngừng lưu, mạng lỗi thì còn lưu lại được", async () => {
  retitle("Của tôi");
  answer = async () => Promise.reject(Object.assign(new Error("mất mạng"), { status: 0 }));
  assert.equal(await editor.flush(), false);
  assert.deepEqual([editor.state, editor.failure], ["failed", "mất mạng"]);

  retitle("Của tôi nữa");
  answer = async () => Promise.reject(Object.assign(new Error("Lê Gia Bảo vừa sửa"), { status: 409 }));
  assert.equal(await editor.flush(), false);
  retitle("Không lưu");
  assert.equal(await editor.flush(), false);
  assert.deepEqual([editor.state, sent.length], ["conflict", 2]);
});

test("hoàn tác gom các chữ gõ liền nhau ở một ô thành một bước", () => {
  retitle("P", "ten");
  retitle("Ph", "ten");
  retitle("Phép", "ten");
  editor.change((manifest) => manifest.entities.push({ name: "loai", title: "Loại", fields: [] }));

  editor.undo();
  assert.deepEqual([editor.manifest.title, editor.manifest.entities.length], ["Phép", 1]);
  editor.undo();
  assert.equal(editor.manifest.title, "Nghỉ phép");
  editor.undo();
  editor.redo();
  editor.redo();
  assert.deepEqual([editor.manifest.title, editor.manifest.entities.length, editor.future.length], ["Phép", 2, 0]);
  clearTimeout(editor.timer);
});

test("mỗi lỗi chỉ đúng mục, bảng và trường cần sửa", () => {
  const place = (path, message = "Thông báo của máy chủ.") => {
    const { tab, entity, field, where, text } = placeOf({ path, message }, editor.manifest);
    return [tab, entity, field, where, text];
  };

  assert.deepEqual(place(["entities", 0, "fields", 0, "title"]), ["du-lieu", 0, 0, "Bảng Đơn, trường 1", "Hãy nhập tên."]);
  assert.deepEqual(place(["entities", 0, "access"]), ["vai-tro", 0, null, "Bảng Đơn", "Chưa có vai trò nào được dùng bảng này."]);
  assert.deepEqual(place(["entities"]), ["du-lieu", null, null, "Dữ liệu", "Thông báo của máy chủ."]);
  assert.deepEqual(place(["roles", 1, "description"]), ["vai-tro", null, null, "Vai trò", "Hãy nhập tên vai trò."]);
  assert.deepEqual(place(["title"]), ["thong-tin", null, null, "Thông tin", "Hãy nhập tên ứng dụng."]);
});
