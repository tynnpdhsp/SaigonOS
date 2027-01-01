// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import { test } from "node:test";
import { forgetField, sentence } from "../../src/saigonos/stack/core/saigonos_core/web/console/js/model/automations.js";
import { renameField } from "../../src/saigonos/stack/core/saigonos_core/web/console/js/model/places.js";
import {
  addressProblem,
  addService,
  cleanAddress,
  readJson,
  serviceOf,
  setMethod,
  tidyServices,
  useService,
} from "../../src/saigonos/stack/core/saigonos_core/web/console/js/model/services.js";

const AI = { name: "AI của trường", url: "https://ai.example.com/v1", header: "Authorization", prefix: "Bearer " };
const fields = () => [
  { name: "ten", title: "Tên" },
  { name: "tom_tat", title: "Tóm tắt", type: "long_text" },
  { name: "anh", title: "Ảnh", type: "file" },
];
const app = (...doings) => ({
  name: "gop-y",
  roles: [{ name: "gop-y.quan-ly" }],
  entities: [{ name: "y_kien", title: "Ý kiến", fields: fields(), access: [], automations: [{ name: "viec", title: "Việc", on: { event: "create" }, do: doings }] }],
});
const call = () => ({ kind: "call", service: "", method: "POST", path: "/" });

function withAi() {
  const manifest = app(call());
  const [entity] = manifest.entities;
  const [doing] = entity.automations[0].do;
  const service = addService(manifest, AI);
  service.ai = true;
  useService(manifest, entity, doing, service);
  return { manifest, entity, doing };
}

test("service AI có khóa theo tên ứng dụng và lời gọi được khai sẵn", () => {
  const { manifest, doing } = withAi();

  assert.deepEqual(manifest.services, [{ name: "ai-cua-truong", url: AI.url, key: "GOP_Y_AI_CUA_TRUONG_KEY", header: "Authorization", prefix: "Bearer ", calls: [{ method: "POST", path: "/chat/completions" }] }]);
  assert.equal(doing.path, "/chat/completions");
  assert.deepEqual(doing.results, [{ field: "tom_tat", path: "choices.0.message.content" }]);
});

test("lời gọi của service đi theo đường dẫn đang dùng, tên trường thành dấu sao", () => {
  const manifest = app(call(), { kind: "notify" });
  const [entity] = manifest.entities;
  const [doing] = entity.automations[0].do;
  useService(manifest, entity, doing, addService(manifest, { ...AI, name: "tra cứu" }));
  doing.path = "/cong-ty/{ten}/x?a={tom_tat}";
  tidyServices(manifest);

  assert.deepEqual(serviceOf(manifest, "tra-cuu").calls, [{ method: "GET", path: "/cong-ty/*/x" }]);
  entity.automations[0].do.shift();
  tidyServices(manifest);
  assert.equal("services" in manifest, false);
});

test("hai service trùng tên nhận hai tên khác nhau", () => {
  const manifest = app(call());
  addService(manifest, AI);

  assert.equal(addService(manifest, AI).name, "ai-cua-truong-2");
});

test("đổi tên trường thì yêu cầu gửi AI, đường dẫn và trường nhận kết quả đổi theo", () => {
  const { manifest, entity, doing } = withAi();
  doing.json.messages[0].content = "Tóm tắt {ten}";
  doing.path = "/chat/{ten}";
  const [name, summary] = entity.fields;

  renameField(manifest, entity, name, "ho_ten");
  renameField(manifest, entity, summary, "y_chinh");

  assert.equal(doing.json.messages[0].content, "Tóm tắt {ho_ten}");
  assert.equal(doing.path, "/chat/{ho_ten}");
  assert.equal(doing.results[0].field, "y_chinh");
  forgetField(manifest, entity, "y_chinh");
  assert.deepEqual(doing.results, []);
});

test("câu tóm tắt nói rõ service và trường nhận kết quả", () => {
  const { manifest, entity } = withAi();

  assert.equal(sentence(manifest, entity, entity.automations[0]), "Khi thêm dòng: gọi service ai-cua-truong rồi ghi vào Tóm tắt.");
});

test("lời gọi GET không giữ nội dung JSON", () => {
  const doing = { ...call(), json: { a: 1 } };
  setMethod(doing, "GET");

  assert.deepEqual(doing, { kind: "call", service: "", method: "GET", path: "/" });
});

test("nội dung JSON chỉ nhận đối tượng hoặc danh sách", () => {
  assert.deepEqual(readJson('{"a": ["{ten}"]}'), { value: { a: ["{ten}"] } });
  assert.deepEqual(readJson(" "), { value: undefined });
  assert.match(readJson("{a: 1}").problem, /chưa đúng dạng JSON/);
  assert.match(readJson("12").problem, /đối tượng hoặc danh sách/);
});

test("địa chỉ dán cả phần chat/completions vẫn dùng được", () => {
  assert.equal(cleanAddress(" https://ai.example.com/v1/chat/completions/ "), "https://ai.example.com/v1");
  assert.equal(addressProblem("https://ai.example.com/v1"), null);
  assert.match(addressProblem("ai.example.com"), /https/);
  assert.match(addressProblem("ftp://ai.example.com"), /https/);
  assert.match(addressProblem("https://ai.example.com/?a=1"), /không kèm/);
});
