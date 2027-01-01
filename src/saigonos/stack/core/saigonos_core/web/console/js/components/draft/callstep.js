// SPDX-License-Identifier: Apache-2.0
import { ask } from "../../../../shared/js/components/dialog.js";
import { h, icon } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import {
  addressProblem,
  addService,
  AI_ADDRESS,
  answerField,
  cleanAddress,
  hasBody,
  isAi,
  METHODS,
  readJson,
  RESULT_LIMIT,
  resultFields,
  serviceOf,
  SERVICE_LIMIT,
  setMethod,
  tidyServices,
  useService,
} from "../../model/services.js";
import { shownText, storedText } from "../../model/words.js";
import { wordsInput } from "./wordsinput.js";

const NEW_AI = "+ai";
const NEW_OTHER = "+khac";
const typing = new Map();
const HEADER = { header: "Authorization", prefix: "Bearer " };

function askService({ ai, now = null, used = false }) {
  const given = { name: now?.name ?? (ai ? "ai" : ""), url: now?.url ?? (ai ? AI_ADDRESS : ""), header: now?.header ?? HEADER.header, prefix: now ? (now.prefix ?? "") : HEADER.prefix };
  const field = (id, title, name, options = {}, props = {}) => labeled(id, title, textInput(id, given[name], (value) => (given[name] = value), { maxlength: "200", ...props }), options);
  return ask({
    title: now ? `Sửa service ${now.name}` : ai ? "Thêm service AI" : "Thêm service bên ngoài",
    text: ai ? "Dùng được mọi service AI có API kiểu OpenAI, ví dụ OpenRouter, OpenAI hoặc Ollama." : "Service nhận lời gọi HTTP và trả về JSON. Khóa được nhập ở trang Khóa và mật khẩu sau khi phát hành.",
    wide: true,
    body: h(
      "div",
      { class: "fields" },
      now ? null : field("sv-ten", "Tên service", "name", { needed: true, hint: "Ví dụ: tra-cuu-thue." }, { maxlength: "31" }),
      field("sv-dia-chi", "Địa chỉ", "url", { needed: true, hint: ai ? "Phần đứng trước /chat/completions." : "Phần chung của mọi lời gọi." }, { inputmode: "url", placeholder: "https://api.example.com/v1" }),
      field("sv-header", "Header mang khóa", "header", { needed: true }, { maxlength: "60" }),
      field("sv-prefix", "Chữ đặt trước khóa", "prefix", { hint: "Để trống nếu service chỉ nhận khóa." }, { maxlength: "30" }),
    ),
    action: now ? "Lưu" : "Thêm service",
    work: async (give) => {
      given.url = cleanAddress(given.url);
      const wrong = addressProblem(given.url) ?? (given.header.trim() ? null : "Hãy nhập tên header mang khóa.") ?? (now || given.name.trim() ? null : "Hãy nhập tên service.");
      if (wrong) {
        return wrong;
      }
      give({ ...given, header: given.header.trim(), used });
      return null;
    },
  });
}

export function callInputs({ id, editor, entity, doing, operands, usable, put, problem, refresh }) {
  const services = editor.manifest.services ?? [];
  const service = serviceOf(editor.manifest, doing.service);
  const ai = isAi(service);

  async function add(wantsAi) {
    const made = await askService({ ai: wantsAi });
    if (made) {
      put((step, owner, manifest) => {
        const fresh = addService(manifest, made.value);
        fresh.ai = wantsAi;
        useService(manifest, owner, step, fresh);
      });
      refresh();
    }
  }

  async function edit() {
    const made = await askService({ ai, now: service });
    if (made) {
      const { url, header, prefix } = made.value;
      put((step, owner, manifest) => {
        const target = serviceOf(manifest, service.name);
        Object.assign(target, { url, header });
        if (prefix) {
          target.prefix = prefix;
        } else {
          delete target.prefix;
        }
      });
      refresh();
    }
  }

  const more = services.length < SERVICE_LIMIT ? [{ value: NEW_AI, title: "Thêm service AI…" }, { value: NEW_OTHER, title: "Thêm service khác…" }] : [];
  const choices = [...(service ? [] : [{ value: "", title: "Chọn service" }]), ...services.map((item) => ({ value: item.name, title: item.name })), ...more];
  const choose = (name) => {
    if (name === NEW_AI || name === NEW_OTHER) {
      refresh();
      add(name === NEW_AI);
    } else if (name) {
      put((step, owner, manifest) => useService(manifest, owner, step, serviceOf(manifest, name)));
    }
  };
  const chooser = labeled(
    id("service"),
    "Service",
    h(
      "div",
      { class: "with-button" },
      selectInput(id("service"), service ? doing.service : "", choices, choose),
      service ? button("Sửa", edit, { kind: "secondary" }) : null,
    ),
    { needed: true, wide: true, problem: service ? null : "Hãy chọn hoặc thêm một service.", hint: service?.url },
  );
  if (!service) {
    const adding = h("div", { class: "field field-wide actions" }, button("Thêm service AI", () => add(true), { kind: "secondary", symbol: "plus" }), button("Thêm service khác", () => add(false), { kind: "secondary", symbol: "plus" }));
    return services.length > 0 ? chooser : [chooser, adding];
  }

  const fields = resultFields(entity).map((field) => ({ value: field.name, title: field.title }));
  const said = problem("json") ?? problem();
  const words = (key, title, text, save, options) => wordsInput({ id: id(key), title, text, operands, usable, put: save, leave: refresh, ...options });

  if (ai) {
    const message = doing.json?.messages?.at(-1);
    return [
      chooser,
      labeled(id("mo-hinh"), "Mô hình", textInput(id("mo-hinh"), doing.json?.model ?? "", (value) => put((step) => (step.json.model = value.trim()), "mo-hinh"), { maxlength: "120", placeholder: "Ví dụ: openai/gpt-oss-120b", onblur: refresh }), {
        needed: true,
        wide: true,
        hint: "Tên đúng như trang của nơi cung cấp AI.",
        problem: doing.json?.model ? null : said,
      }),
      words("yeu-cau", "Yêu cầu gửi tới AI", message?.content, (text) => put((step) => (step.json.messages.at(-1).content = text), "yeu-cau"), {
        rows: 5,
        most: 5000,
        needed: true,
        hint: "AI chỉ nhận những gì viết ở đây. Ví dụ: Tóm tắt nội dung sau trong một câu.",
        problem: doing.json?.model ? said : null,
      }),
      labeled(id("ket-qua", 0), "Ghi câu trả lời vào", selectInput(id("ket-qua", 0), doing.results?.[0]?.field ?? "", [{ value: "", title: "Không ghi" }, ...fields], (value) => put((step) => (step.results = value ? [{ field: value, path: step.results?.[0]?.path ?? "choices.0.message.content" }] : []))), {
        wide: true,
        problem: problem("results"),
        hint: "Với trường chọn từ danh sách, hãy yêu cầu AI chỉ trả lời đúng một lựa chọn.",
      }),
    ];
  }

  const text = typing.get(id("json")) ?? (doing.json === undefined ? "" : JSON.stringify(doing.json, null, 2));
  const reading = readJson(storedText(text, operands));
  const body = h(
    "textarea",
    {
      id: id("json"),
      class: "input code",
      rows: "6",
      spellcheck: "false",
      maxlength: "20000",
      oninput: ({ target }) => {
        typing.set(id("json"), target.value);
        const read = readJson(storedText(target.value, operands));
        if (!read.problem) {
          put((step) => (read.value === undefined ? delete step.json : (step.json = read.value)), "json");
        }
      },
      onblur: () => {
        if (!readJson(storedText(typing.get(id("json")) ?? "{}", operands)).problem) {
          typing.delete(id("json"));
        }
        refresh();
      },
    },
    shownText(text, operands),
  );
  const results = doing.results ?? [];
  return [
    chooser,
    labeled(id("cach"), "Cách gọi", selectInput(id("cach"), doing.method, METHODS.map((method) => ({ value: method, title: method })), (value) => put((step, owner, manifest) => {
      setMethod(step, value);
      tidyServices(manifest);
    }))),
    words("duong-dan", "Đường dẫn", doing.path, (value) => put((step, owner, manifest) => {
      step.path = value.startsWith("/") ? value : `/${value}`;
      tidyServices(manifest);
    }, "duong-dan"), { most: 500, needed: true, hint: `Nối vào sau ${service.url}. Ví dụ: /cong-ty/[Mã số thuế].`, problem: problem("path") ?? said }),
    hasBody(doing.method) ? labeled(id("json"), "Nội dung JSON", body, { wide: true, problem: reading.problem ?? problem("json"), hint: "Viết tên trường trong ngoặc vuông, bên trong dấu nháy. Ví dụ: {\"ten\": \"[Tên]\"}." }) : null,
    h(
      "div",
      { class: "field field-wide", "data-key": id("ket-qua") },
      h("span", { class: "field-label" }, "Ghi kết quả vào trường"),
      h(
        "ol",
        { class: "doers" },
        results.map((result, place) =>
          h(
            "li",
            { "data-key": id("ket-qua", place) },
            textInput(id("vi-tri", place), result.path, (value) => put((step) => (step.results[place].path = value.trim()), `vi-tri-${place}`), { maxlength: "200", placeholder: "data.ten", "aria-label": `Vị trí của kết quả ${place + 1}`, onblur: refresh }),
            selectInput(id("ket-qua", place), result.field, fields, (value) => put((step) => (step.results[place].field = value)), { "aria-label": `Trường nhận kết quả ${place + 1}` }),
            h("button", { type: "button", class: "icon-button small", "aria-label": "Bỏ kết quả này", onclick: () => put((step) => step.results.splice(place, 1)) }, icon("close")),
          ),
        ),
      ),
      problem("results") ? h("p", { class: "field-problem" }, problem("results")) : null,
      h("p", { class: "field-hint" }, "Vị trí là các tên trong JSON trả về, cách nhau bằng dấu chấm. Phần tử của danh sách đếm từ 0."),
      button("Thêm kết quả", () => put((step) => (step.results = [...(step.results ?? []), { field: answerField(entity, results.map((other) => other.field)) || fields[0].value, path: "" }])), { kind: "secondary", symbol: "plus", disabled: fields.length === 0 || results.length >= RESULT_LIMIT }),
    ),
  ];
}
