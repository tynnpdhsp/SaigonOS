// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput, tick } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { forgetValue } from "../../model/follow.js";
import { operandsOf } from "../../model/formula.js";
import { deadlineText, doerChoices, doerFrom, doerText, dropAction, dropState, NOTES, retitleAction, retitleState, STYLES, tidyAction, tidyState, UNITS, valueOfDoer } from "../../model/flows.js";
import { moved } from "../../model/manifest.js";
import { numberOf, numberText } from "../../model/numbers.js";
import { said } from "../../model/problems.js";
import { COLORS, isComputed, kindOf } from "../../model/types.js";
import { conditionList } from "./conditions.js";

const MOST_DOERS = 10;
const NO_DEADLINE = { value: "", title: "Không có hạn" };
const AFTER = { value: "after", title: "Sau một khoảng thời gian" };
const ONLY_REMIND = { value: "", title: "Báo cho người xử lý và người tạo" };
const VOTES = [
  { value: "", title: "Một người" },
  { value: "all", title: "Mọi người ở trên" },
  ...[2, 3, 4, 5, 6, 7, 8, 9, 10].map((count) => ({ value: String(count), title: `Đủ ${count} người` })),
];

const pick = (id, title, checked, onchange) =>
  h("label", { class: "choice", "data-key": id }, h("input", { id, type: "checkbox", checked, onchange: (event) => onchange(event.target.checked) }), h("span", {}, title));

function row({ key, opened, title, tags, wrong, toggle, details }) {
  return h(
    "li",
    { class: opened ? "field-row opened" : "field-row", "data-key": key },
    h(
      "div",
      { class: "field-line" },
      h("button", { type: "button", class: "field-open rule-open", "aria-expanded": String(opened), onclick: toggle }, h("span", { class: "field-title" }, title), h("span", { class: "field-tags" }, tags, wrong ? h("span", { class: "tag tag-red" }, "Cần sửa") : null), icon(opened ? "up" : "down")),
    ),
    opened ? details() : null,
  );
}

export function flowParts(editor, at, refresh, toggle) {
  const entity = editor.manifest.entities[at];
  const flow = entity.workflow;
  const live = editor.published.entity(entity.name)?.workflow ?? null;
  const titleOf = (name) => flow.states.find((state) => state.name === name)?.title || "chưa chọn";
  const opened = editor.openedStep ?? {};

  function tools(part, index) {
    const id = (name) => `${part}-${index}-${name}`;
    const places = [at, "workflow", part, index];
    return {
      id,
      change: (edit, key = null) =>
        editor.change((manifest) => {
          const target = manifest.entities[at];
          edit(target.workflow[part][index], target, manifest);
        }, key && `${at}-${id(key)}`),
      problem: (...path) => {
        const found = editor.problemAt("entities", ...places, ...path);
        return found && said(found);
      },
      under: (...path) => {
        const [found] = editor.problemsUnder("entities", ...places, ...path);
        return found && said(found);
      },
    };
  }

  function deadlineInputs(state, { id, change, problem, under }) {
    const { deadline } = state;
    const moments = entity.fields.filter((field) => field.title && ["date", "datetime"].includes(kindOf(entity, field, editor.kinds)) && field.type !== "rollup");
    const source = deadline ? (deadline.field ? `field:${deadline.field}` : "after") : "";
    const put = (values, key = null) =>
      change((item) => {
        item.deadline = { ...item.deadline, ...values };
        Object.keys(item.deadline).filter((name) => item.deadline[name] === undefined || item.deadline[name] === "").forEach((name) => delete item.deadline[name]);
      }, key);
    const pick = (value) =>
      change((item) => {
        const { remind, then } = item.deadline ?? {};
        const kept = { ...(remind ? { remind } : {}), ...(then ? { then } : {}) };
        item.deadline = value === "" ? undefined : value === "after" ? { after: 2, unit: "workdays", ...kept } : { field: value.slice(6), ...kept };
        if (!item.deadline) {
          delete item.deadline;
        }
      });
    const automatic = flow.actions.filter((action) => action.title && action.from.includes(state.name) && !action.fields?.length && action.note !== "required" && !action.votes);
    return [
      labeled(id("han"), "Hạn xử lý", selectInput(id("han"), source, [NO_DEADLINE, AFTER, ...moments.map((field) => ({ value: `field:${field.name}`, title: `Theo trường ${field.title}` }))], pick), { problem: problem("deadline") ?? under("deadline", "field") }),
      source === "after"
        ? labeled(
            id("so-han"),
            "Thời gian",
            h(
              "div",
              { class: "pair" },
              textInput(id("so-han"), numberText(deadline.after), (typed) => put({ after: numberOf(typed) }, "so-han"), { inputmode: "numeric", onblur: refresh }),
              selectInput(id("don-vi"), deadline.unit ?? "workdays", UNITS, (unit) => put({ unit }), { "aria-label": "Đơn vị" }),
            ),
            { problem: under("deadline", "after"), hint: deadline.unit === "workdays" || !deadline.unit ? "Ngày nghỉ được nhập ở trang Hệ thống." : null },
          )
        : null,
      deadline
        ? labeled(id("nhac"), "Nhắc trước hạn", h("div", { class: "measured" }, textInput(id("nhac"), numberText(deadline.remind), (typed) => put({ remind: numberOf(typed) }, "nhac"), { inputmode: "numeric", placeholder: "Không nhắc", onblur: refresh }), h("span", { class: "unit" }, "giờ")), { problem: under("deadline", "remind") })
        : null,
      deadline
        ? labeled(id("qua-han"), "Khi quá hạn", selectInput(id("qua-han"), deadline.then ?? "", [ONLY_REMIND, ...automatic.map((action) => ({ value: action.name, title: `Tự chọn ${action.title}` }))], (then) => put({ then })), { problem: under("deadline", "then") })
        : null,
    ];
  }

  function stateRow(state, index) {
    const kit = tools("states", index);
    const { id, change, problem } = kit;
    const isOpen = opened.part === "states" && opened.index === index;
    const color = COLORS.find((item) => item.color === (state.color ?? "gray"));
    const put = (key, value) =>
      change((item) => {
        item[key] = value;
        tidyState(item);
      });
    const details = () =>
      h(
        "div",
        { class: "field-editor" },
        h(
          "div",
          { class: "fields" },
          labeled(
            id("ten"),
            "Tên trạng thái",
            textInput(id("ten"), state.title, (typed) => change((item, target, manifest) => retitleState(manifest, target, live, item, typed), "ten"), { maxlength: "100", placeholder: "Ví dụ: Chờ duyệt", onblur: refresh }),
            { needed: true, problem: problem("title") ?? problem("name") },
          ),
          labeled(id("mau"), "Màu của nhãn", selectInput(id("mau"), color.color, COLORS.map((item) => ({ value: item.color, title: item.title })), (value) => put("color", value))),
          deadlineInputs(state, kit),
        ),
        h(
          "div",
          { class: "field-ticks flow-ticks" },
          tick(id("sua-duoc"), "Sửa và xóa được dòng ở trạng thái này", state.editable, (checked) => put("editable", checked), "Người có quyền sửa, xóa ở mục Vai trò và quyền mới làm được."),
          tick(id("chuyen"), "Cho chuyển người xử lý", state.handover, (checked) => put("handover", checked), "Người đang phải xử lý chọn được người khác làm thay ở dòng đó."),
        ),
        problem() ? h("p", { class: "field-problem" }, problem()) : null,
        h(
          "div",
          { class: "actions" },
          index > 0
            ? button("Đặt làm trạng thái đầu", () => {
                editor.openedStep = { part: "states", index: 0 };
                editor.change((manifest) => moved(manifest.entities[at].workflow.states, index, 0));
              }, { kind: "secondary" })
            : null,
          button("Xóa trạng thái", () => {
            editor.openedStep = null;
            change((item, target, manifest) => {
              dropState(target, item);
              forgetValue(manifest, target, "state", item.name);
            });
          }, { kind: "danger-line", symbol: "trash", disabled: flow.states.length <= 2 }),
        ),
      );
    const tags = [
      index === 0 ? h("span", { class: "tag tag-gray" }, "Trạng thái đầu") : null,
      state.editable ? h("span", { class: "tag tag-gray" }, "Sửa được") : null,
      state.deadline ? h("span", { class: "tag tag-gray" }, deadlineText(state, entity)) : null,
    ];
    const title = h("span", { class: `tag tag-${color.color}` }, state.title || "Chưa đặt tên");
    return row({ key: `states-${index}`, opened: isOpen, title, tags, wrong: Boolean(kit.under()), toggle: () => toggle("states", index), details });
  }

  function doerInputs(action, { id, change, problem, under }) {
    const choices = doerChoices(editor.manifest, entity);
    const put = (index, value) => change((item) => (item.by[index] = doerFrom(value)));
    return h(
      "div",
      { class: "field field-wide", "data-key": id("ai") },
      h("span", { class: "field-label" }, "Ai được bấm"),
      h(
        "ol",
        { class: "doers" },
        action.by.map((doer, index) =>
          h(
            "li",
            { "data-key": id(`ai-${index}`) },
            selectInput(id(`ai-${index}`), valueOfDoer(doer), choices, (value) => put(index, value), { "aria-label": `Người được bấm ${index + 1}` }),
            h("button", { type: "button", class: "icon-button small", "aria-label": "Bỏ người này", onclick: () => change((item) => item.by.splice(index, 1)) }, icon("close")),
          ),
        ),
      ),
      action.by.length === 0 ? h("p", { class: "field-hint" }, "Không chọn ai thì chỉ hệ thống tự thực hiện khi quá hạn.") : null,
      problem("by") ?? under("by") ? h("p", { class: "field-problem" }, problem("by") ?? under("by")) : null,
      button("Thêm người", () => change((item) => item.by.push(doerFrom(choices.find((choice) => choice.value !== "own")?.value ?? "own"))), { kind: "secondary", symbol: "plus", disabled: action.by.length >= MOST_DOERS }),
    );
  }

  function actionRow(action, index) {
    const kit = tools("actions", index);
    const { id, change, problem, under } = kit;
    const isOpen = opened.part === "actions" && opened.index === index;
    const put = (key, value) =>
      change((item) => {
        item[key] = value;
        tidyAction(item);
      });
    const flip = (key, name) => (checked) => put(key, checked ? [...(action[key] ?? []), name] : (action[key] ?? []).filter((item) => item !== name));
    const need = (name) => (checked) =>
      change((item) => {
        item.fields = [...(item.fields ?? []).filter((other) => other !== name), ...(checked ? [name] : [])];
        item.optional &&= item.optional.filter((other) => other !== name);
        tidyAction(item);
      });
    const askable = entity.fields.filter((field) => field.title && !isComputed(field));
    const states = flow.states.map((state) => ({ value: state.name, title: state.title || "Chưa đặt tên" }));
    const several = action.by.some((doer) => !doer.own);
    const details = () =>
      h(
        "div",
        { class: "field-editor" },
        h(
          "div",
          { class: "fields" },
          labeled(
            id("chu"),
            "Chữ trên nút",
            textInput(id("chu"), action.title, (typed) => change((item, target) => retitleAction(target, live, item, typed), "chu"), { maxlength: "100", placeholder: "Ví dụ: Duyệt", onblur: refresh }),
            { needed: true, problem: problem("title") ?? problem("name") },
          ),
          labeled(id("toi"), "Bấm xong, dòng chuyển sang", selectInput(id("toi"), action.to, states, (value) => put("to", value)), { problem: problem("to") }),
          h(
            "div",
            { class: "field field-wide", "data-key": id("tu") },
            h("span", { class: "field-label" }, "Nút hiện khi dòng ở trạng thái"),
            h("div", { class: "choices tight" }, states.map(({ value, title }) => pick(id(`tu-${value}`), title, action.from.includes(value), flip("from", value)))),
            problem("from") ?? under("from") ? h("p", { class: "field-problem" }, problem("from") ?? under("from")) : null,
          ),
          doerInputs(action, kit),
          labeled(id("phieu"), "Cần bao nhiêu người bấm", selectInput(id("phieu"), String(action.votes ?? ""), VOTES, (value) => put("votes", value === "all" ? value : Number(value) || undefined), { disabled: action.by.some((doer) => doer.own) }), { problem: problem("votes") }),
          labeled(id("y-kien"), "Ý kiến của người bấm", selectInput(id("y-kien"), action.note ?? "optional", NOTES, (value) => put("note", value))),
          h(
            "div",
            { class: "field field-wide", "data-key": id("dien") },
            h("span", { class: "field-label" }, "Trường phải điền khi bấm"),
            h("div", { class: "choices tight" }, askable.map((field) => pick(id(`dien-${field.name}`), field.title, action.fields?.includes(field.name) ?? false, need(field.name)))),
            under("fields") ? h("p", { class: "field-problem" }, under("fields")) : null,
          ),
          h(
            "div",
            { class: "field field-wide", "data-key": id("hoi-them") },
            h("span", { class: "field-label" }, "Trường hỏi thêm khi bấm, để trống cũng được"),
            h("div", { class: "choices tight" }, askable.filter((field) => !action.fields?.includes(field.name)).map((field) => pick(id(`hoi-${field.name}`), field.title, action.optional?.includes(field.name) ?? false, flip("optional", field.name)))),
            under("optional") ? h("p", { class: "field-problem" }, under("optional")) : null,
          ),
          h(
            "div",
            { class: "field field-wide", "data-key": id("khi") },
            h("span", { class: "field-label" }, "Chỉ bấm được khi"),
            action.when?.length ? null : h("p", { class: "field-hint condition-none" }, "Luôn bấm được."),
            conditionList({
              id: id("khi"),
              conditions: action.when ?? [],
              operands: operandsOf(editor.manifest, entity),
              kinds: editor.kinds,
              change: (edit, key) =>
                change((item) => {
                  item.when ??= [];
                  edit(item.when);
                  tidyAction(item);
                }, key),
              problemOf: (place) => under("when", place),
              refresh,
            }),
          ),
          labeled(id("kieu"), "Kiểu nút", selectInput(id("kieu"), action.style ?? (action.side ? "secondary" : "primary"), STYLES, (value) => put("style", value))),
        ),
        h(
          "div",
          { class: "field-ticks flow-ticks" },
          tick(id("phu"), "Hành động phụ", action.side, (checked) => put("side", checked), "Ví dụ Thu hồi, Hủy. Dòng không được tính là đang chờ người có nút này."),
          several ? tick(id("nguoi-tao"), "Người tạo cũng bấm được nếu có vai trò trên", action.owner_too, (checked) => put("owner_too", checked), "Mặc định không ai tự duyệt được dòng của mình.") : null,
        ),
        problem() ? h("p", { class: "field-problem" }, problem()) : null,
        h("div", { class: "actions" }, button("Xóa hành động", () => {
          editor.openedStep = null;
          change((item, target) => dropAction(target, item));
        }, { kind: "danger-line", symbol: "trash", disabled: flow.actions.length === 1 })),
      );
    const title = [
      h("strong", {}, action.title || "Nút chưa có chữ"),
      h("span", { class: "flow-sentence" }, `${doerText(editor.manifest, entity, action)} bấm khi ${action.from.map(titleOf).join(", ")}, chuyển sang ${titleOf(action.to)}.`),
    ];
    const tags = [
      action.votes ? h("span", { class: "tag tag-gray" }, action.votes === "all" ? "Mọi người" : `${action.votes} người`) : null,
      action.when?.length ? h("span", { class: "tag tag-gray" }, "Có điều kiện") : null,
      action.side ? h("span", { class: "tag tag-gray" }, "Phụ") : null,
    ];
    return row({ key: `actions-${index}`, opened: isOpen, title, tags, wrong: Boolean(under()), toggle: () => toggle("actions", index), details });
  }

  return { states: () => flow.states.map(stateRow), actions: () => flow.actions.map(actionRow) };
}
