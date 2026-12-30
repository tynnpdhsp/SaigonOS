// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput, tick } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { doerChoices, doerFrom, isNumber, startFlow, STARTS } from "../../model/flows.js";
import { numberOf, numberText } from "../../model/numbers.js";

const ASKED = {
  first: { one: "Người duyệt", two: "Người duyệt cấp một", handle: "Bộ phận tiếp nhận" },
  second: { two: "Người duyệt cấp hai" },
};
const FIRST_STATE = { value: "", title: "Trạng thái đầu tiên" };

// Vai trò đứng sau thường là cấp duyệt, nên chọn sẵn từ vai trò thứ hai trở đi
function suggested(manifest, entity) {
  const choices = doerChoices(manifest, entity, { own: false });
  const roles = manifest.roles.filter((role) => role.description);
  const known = (value) => (choices.some((choice) => choice.value === value) ? value : (choices[0]?.value ?? ""));
  return { first: known(`unit:${roles[1]?.name}`), second: known(`role:${(roles[2] ?? roles[1])?.name}`) };
}

export function flowStart(editor, at, refresh, done) {
  let picked = null;
  let answers = {};
  const view = () => editor.manifest.entities[at];
  const live = () => editor.published.entity(view().name);

  function choose(kind) {
    picked = picked === kind ? null : kind;
    const numbers = view().fields.filter((field) => field.title && isNumber(field));
    answers = { ...suggested(editor.manifest, view()), limited: false, field: numbers[0]?.name ?? "", value: undefined };
    refresh();
  }

  const set = (key, value) => {
    answers = { ...answers, [key]: value };
    refresh();
  };

  function limitInputs(numbers) {
    if (numbers.length === 0) {
      return h("p", { class: "field-hint field-wide" }, "Muốn cấp hai chỉ duyệt khi vượt một mức, hãy thêm trường số vào bảng trước, ví dụ Số tiền.");
    }
    return [
      h("div", { class: "field field-wide" }, tick("quy-trinh-muc", "Cấp hai chỉ duyệt khi vượt một mức", answers.limited, (checked) => set("limited", checked))),
      answers.limited ? labeled("quy-trinh-muc-truong", "Khi trường", selectInput("quy-trinh-muc-truong", answers.field, numbers.map((field) => ({ value: field.name, title: field.title })), (value) => set("field", value))) : null,
      answers.limited
        ? labeled("quy-trinh-muc-so", "Lớn hơn", textInput("quy-trinh-muc-so", numberText(answers.value), (typed) => (answers.value = numberOf(typed)), { inputmode: "decimal", placeholder: "Ví dụ: 5.000.000", onblur: refresh }), { needed: true })
        : null,
    ];
  }

  function make() {
    const { first, second, limited, field, value } = answers;
    const limit = limited && value !== undefined ? { field, value } : null;
    editor.change((manifest) => startFlow(manifest, manifest.entities[at], picked, { first: doerFrom(first), second: doerFrom(second), limit }, answers.existing || null));
    done();
  }

  function questions(start) {
    const entity = view();
    const choices = doerChoices(editor.manifest, entity, { own: false });
    const numbers = entity.fields.filter((field) => field.title && isNumber(field));
    const missing = answers.limited && picked === "two" && answers.value === undefined;
    const doers = ["first", "second"].filter((key) => start.asks.includes(key));
    return h(
      "div",
      { class: "flow-questions", "data-key": `hoi-${start.kind}` },
      h(
        "div",
        { class: "fields" },
        doers.map((key) => labeled(`quy-trinh-${key}`, ASKED[key][start.kind], selectInput(`quy-trinh-${key}`, answers[key], choices, (value) => set(key, value)))),
        start.asks.includes("limit") ? limitInputs(numbers) : null,
        live()
          ? labeled(
              "quy-trinh-cu",
              "Các dòng đã có chuyển sang",
              selectInput("quy-trinh-cu", answers.existing ?? "", [FIRST_STATE, ...endsOf(start, entity)], (value) => set("existing", value)),
              { hint: "Bảng đang có dữ liệu. Dòng đã xử lý xong thì chọn một trạng thái kết thúc." },
            )
          : null,
      ),
      h("div", { class: "actions" }, button("Dùng quy trình này", make, { disabled: missing || (start.asks.includes("first") && !answers.first) })),
    );
  }

  function endsOf(start, entity) {
    const first = doerFrom(answers.first || "own");
    const made = start.make(editor.manifest, { first, second: doerFrom(answers.second || "own"), limit: null }, structuredClone(entity));
    return made.states.slice(1).map((state) => ({ value: state.name, title: state.title }));
  }

  return () =>
    h(
      "div",
      {},
      h("p", { class: "lead" }, "Quy trình cho biết mỗi dòng đang ở bước nào và ai được làm gì ở bước đó. Hãy chọn một mẫu, sau đó sửa từng bước."),
      h(
        "ul",
        { class: "flow-starts" },
        STARTS.map((start) =>
          h(
            "li",
            { "data-key": `mau-${start.kind}` },
            h("button", { type: "button", class: "type-choice", "aria-expanded": String(picked === start.kind), onclick: () => choose(start.kind) }, h("strong", {}, start.title), h("span", {}, start.about)),
            picked === start.kind ? questions(start) : null,
          ),
        ),
      ),
    );
}
