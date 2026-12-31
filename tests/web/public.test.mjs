// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { beforeEach, test } from "node:test";
import { DESCRIBED, WEB } from "./env.mjs";

const { solve, zeroBits } = await import(`${WEB}model/js/utils/puzzle.js`);
const { publicSource } = await import(`${WEB}model/js/services/public.js`);
const { memoryForm } = await import(`${WEB}model/js/services/memoryform.js`);
const { castOf, keptTables } = await import(`${WEB}model/js/utils/samples.js`);
const { logOf } = await import(`${WEB}model/js/utils/turns.js`);
const { Model } = await import(`${WEB}model/js/utils/model.js`);

const DATA = DESCRIBED.reports;
const FORM = DATA.entities[0].form;
const ENTITY = { fields: FORM.fields };
const PLACE = "/core/public/phan-anh/phan_anh";
let sent;
let answers;

function answer(status, data) {
  return { ok: status < 400, status, text: async () => JSON.stringify(data), headers: new Headers() };
}

beforeEach(() => {
  sent = [];
  answers = [];
  URL.createObjectURL = (file) => `blob:${file.name}`;
  globalThis.fetch = async (path, { method, headers, body }) => {
    sent.push({ path, method, headers, body });
    if (method === "GET") {
      return answer(200, { ...FORM, ticket: `ve${sent.length}.1.a`, bits: 4 });
    }
    return answers.length > 0 ? answers.shift() : answer(201, path.includes("/files") ? { id: `f${sent.length}` } : { code: "AAAA-BBBB-CCCC" });
  };
});

const right = (ticket, number, bits) => zeroBits(createHash("sha256").update(`${ticket.split(".")[0]}.${number}`).digest()) >= bits;

test("đáp số làm cho mã băm có đủ bit 0 ở đầu", async () => {
  assert.deepEqual([[0xff], [1, 255], [0, 0x80], [0, 1], [0, 0]].map((digest) => zeroBits(Uint8Array.from(digest))), [0, 7, 8, 15, 16]);
  const ticket = "0123456789abcdef.1800000000.chu-ky";
  assert.ok(right(ticket, await solve(ticket, 10), 10));
});

test("người gửi không cần đăng nhập, file chỉ tải lên lúc bấm gửi", async () => {
  const source = publicSource("phan-anh", "phan_anh");
  await source.open();
  const file = await source.uploadFile({ name: "rac.png", type: "image/png", size: 10, content: { name: "rac.png" } });
  assert.deepEqual([sent.length, await source.fileUrl(file)], [1, "blob:rac.png"]);
  const steps = [];

  const code = await source.send(ENTITY, { noi_dung: "Rác", hinh_anh: [file] }, (text) => steps.push(text));

  assert.equal(code, "AAAA-BBBB-CCCC");
  const [, upload, send] = sent;
  assert.deepEqual([upload.method, upload.path, send.method, send.path], ["PUT", `${PLACE}/files?name=rac.png&type=image%2Fpng`, "POST", PLACE]);
  assert.ok(sent.every(({ headers }) => !("Authorization" in headers)));
  const body = JSON.parse(send.body);
  assert.deepEqual([body.ticket, body.data], ["ve1.1.a", { noi_dung: "Rác", hinh_anh: [{ id: "f2" }] }]);
  assert.equal(upload.headers["X-SaigonOS-Ticket"], "ve1.1.a");
  assert.ok(right(body.ticket, body.answer, 4));
  assert.deepEqual(steps, ["Đang gửi file 1 trong 1…", "Đang gửi…"]);
});

test("gửi lại sau khi sửa ô sai thì không tải file lần nữa, lần gửi sau dùng vé mới", async () => {
  const source = publicSource("phan-anh", "phan_anh");
  await source.open();
  const file = await source.uploadFile({ name: "rac.png", type: "image/png", size: 10, content: {} });
  const values = { noi_dung: null, hinh_anh: [file] };
  answers = [answer(201, { id: "f" }), answer(400, { code: "23502", message: "null value" })];
  await assert.rejects(source.send(ENTITY, values, () => {}), (error) => error.data.code === "23502");

  await source.send(ENTITY, { ...values, noi_dung: "Rác" }, () => {});
  await source.send(ENTITY, { noi_dung: "Khác", hinh_anh: null }, () => {});

  assert.deepEqual(sent.map(({ method }) => method), ["GET", "PUT", "POST", "POST", "GET", "POST"]);
  const tickets = sent.filter(({ method }) => method === "POST").map(({ body }) => JSON.parse(body).ticket);
  assert.deepEqual(tickets, ["ve1.1.a", "ve1.1.a", "ve5.1.a"]);
});

test("vé hết hạn thì xin vé mới rồi gửi lại cả file", async () => {
  const source = publicSource("phan-anh", "phan_anh");
  await source.open();
  const file = await source.uploadFile({ name: "rac.png", type: "image/png", size: 10, content: {} });
  answers = [answer(410, { detail: "Trang đã mở quá lâu" })];

  assert.equal(await source.send(ENTITY, { hinh_anh: [file] }, () => {}), "AAAA-BBBB-CCCC");

  assert.deepEqual(sent.map(({ method }) => method), ["GET", "PUT", "GET", "PUT", "POST"]);
  answers = [answer(429, { detail: "Quá nhiều lần." })];
  await assert.rejects(source.send(ENTITY, {}, () => {}), /Quá nhiều lần/);
  assert.equal(sent.at(-1).method, "POST");
});

test("đổi file sau khi bị báo lỗi thì dùng vé mới, vì vé cũ đã nhận đủ file", async () => {
  const source = publicSource("phan-anh", "phan_anh");
  await source.open();
  const files = [];
  for (const name of "abcdef") {
    files.push(await source.uploadFile({ name: `${name}.png`, type: "image/png", size: 10, content: {} }));
  }
  answers = [...files.slice(1).map(({ id }) => answer(201, { id: `cu${id}` })), answer(400, { code: "23514", message: "Sai." })];
  await assert.rejects(source.send(ENTITY, { hinh_anh: files.slice(0, 5) }, () => {}), (error) => error.data.code === "23514");

  await source.send(ENTITY, { hinh_anh: files.slice(1) }, () => {});

  assert.deepEqual(sent.map(({ method }) => method).join(" "), `GET ${"PUT ".repeat(5)}POST GET ${"PUT ".repeat(5)}POST`);
  const [first, second] = sent.filter(({ method }) => method === "POST").map(({ body }) => JSON.parse(body).ticket);
  assert.notEqual(first, second);
  assert.ok(sent.slice(8, 13).every(({ headers }) => headers["X-SaigonOS-Ticket"] === second));
});

test("file quá lớn bị từ chối ngay khi chọn", async () => {
  const source = publicSource("phan-anh", "phan_anh");

  await assert.rejects(source.uploadFile({ name: "a.png", type: "image/png", size: 11 * 1024 * 1024, content: {} }), /10.MB/);
});

test("phần xem thử nhận biểu mẫu như người chưa đăng nhập rồi tra được kết quả", async () => {
  const cast = castOf(DATA.entities[0].access.flatMap(({ roles }) => roles));
  const tables = keptTables(new Model(DATA, { sub: null }, true).entities, {}, {}, Date.now(), cast);
  const source = memoryForm(DATA, FORM, tables, () => {}, cast);
  const values = { noi_dung: "Đèn đường hỏng", linh_vuc: "khac", gio_on: null, hinh_anh: null, ho_ten: null, dien_thoai: "0901234567" };

  const code = await source.send(null, values);

  const row = tables.phan_anh.at(-1);
  assert.match(code, /^[0-9A-Z]{4}-[0-9A-Z]{4}-[0-9A-Z]{4}$/);
  assert.deepEqual([row.owner, row.owner_name, row.state, row.dien_thoai], [null, "Người gửi công khai", "moi", "0901234567"]);
  assert.ok(logOf(tables).notices.some((notice) => notice.title === "Đèn đường hỏng đang chờ bạn xử lý"));
  const found = await source.result(code.toLowerCase().replaceAll("-", " "));
  assert.deepEqual(Object.keys(found), ["created_at", "so", "state", "tra_loi"]);
  assert.deepEqual([found.state, found.so], ["moi", row.so]);
  await assert.rejects(source.result("0000-0000-0000"), /Không tìm thấy/);
  await assert.rejects(source.send(null, { ...values, noi_dung: null }), (error) => error.data.code === "23502");
});
