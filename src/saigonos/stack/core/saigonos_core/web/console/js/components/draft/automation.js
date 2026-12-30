// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput, tick } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import {
  CYCLES,
  DOING_LIMIT,
  DOINGS,
  dropAutomation,
  EVENTS,
  firstDoing,
  firstMoment,
  linkFields,
  momentFields,
  receiverChoices,
  receiverFrom,
  retitleAutomation,
  sentence,
  shownText,
  startValues,
  storedText,
  tablesToFill,
  valueOfReceiver,
  WEEK,
} from "../../model/automations.js";
import { operandsOf } from "../../model/formula.js";
import { moved } from "../../model/manifest.js";
import { numberOf, numberText } from "../../model/numbers.js";
import { said } from "../../model/problems.js";
import { kindOf } from "../../model/types.js";
import { conditionList } from "./conditions.js";
import { givenRows } from "./given.js";

const MOST_RECEIVERS = 10;
const HERE = { value: "", title: "Dòng này" };
const BEFORE = [
  { value: "before", title: "Trước" },
  { value: "same", title: "Đúng ngày" },
  { value: "after", title: "Sau" },
];
const MONTH_DAYS = [...Array.from({ length: 30 }, (_, index) => ({ value: String(index + 1), title: `Ngày ${index + 1}` })), { value: "31", title: "Ngày cuối tháng" }];
const typing = { id: null, text: "" };

const pick = (id, title, checked, onchange) => h("label", { class: "choice", "data-key": id }, h("input", { id, type: "checkbox", checked, onchange: (event) => onchange(event.target.checked) }), h("span", {}, title));

export function automationRow({ editor, at, index, opened, toggle, refresh }) {
  const entity = editor.manifest.entities[at];
  const item = entity.automations[index];
  const live = editor.published.entity(entity.name);
  const id = (...parts) => ["viec", index, ...parts].join("-");
  const places = ["entities", at, "automations", index];
  const problem = (...path) => {
    const found = editor.problemAt(...places, ...path);
    return found && said(found);
  };
  const under = (...path) => {
    const [found] = editor.problemsUnder(...places, ...path);
    return found && said(found);
  };
  const change = (edit, key = null) =>
    editor.change((manifest) => {
      const target = manifest.entities[at];
      edit(target.automations[index], target, manifest);
    }, key && `${at}-${id(key)}`);
  const rowless = Boolean(item.on.once);
  const operands = operandsOf(editor.manifest, entity);

  function momentInputs() {
    const { event, fields = [], states = [], field, days = 0, at: clock = "08:00", every, on_day: day } = item.on;
    const put = (values, key = null) => change((target) => Object.assign(target.on, values), key);
    const events = EVENTS.filter((option) => (!option.flow || entity.workflow) && (option.event !== "day" || momentFields(entity).length > 0)).map((option) => ({ value: option.event, title: option.title }));
    const flip = (key, list, name) => (checked) => put({ [key]: checked ? [...list, name] : list.filter((other) => other !== name) });
    const clockInput = labeled(id("gio"), "Lúc", h("input", { id: id("gio"), type: "time", class: "input", value: clock, onchange: ({ target }) => target.value && put({ at: target.value }) }), { problem: problem("on", "at") });
    const side = days === 0 ? "same" : days < 0 ? "before" : "after";
    return [
      labeled(id("khi"), "Chạy lúc nào", selectInput(id("khi"), event, events, (value) => change((target, owner) => (target.on = firstMoment(owner, value)))), { problem: problem("on") }),
      event === "change"
        ? h("div", { class: "field field-wide", "data-key": id("truong") }, h("span", { class: "field-label" }, "Khi một trong các trường này đổi"), h("div", { class: "choices tight" }, entity.fields.filter((other) => other.title).map((other) => pick(id("truong", other.name), other.title, fields.includes(other.name), flip("fields", fields, other.name)))), h("p", { class: "field-hint" }, "Không chọn trường nào thì chạy khi bất kỳ trường nào đổi."))
        : null,
      event === "state" || event === "late"
        ? h(
            "div",
            { class: "field field-wide", "data-key": id("buoc") },
            h("span", { class: "field-label" }, "Ở các trạng thái"),
            h("div", { class: "choices tight" }, entity.workflow.states.filter((state) => state.title && (event === "state" || state.deadline || states.includes(state.name))).map((state) => pick(id("buoc", state.name), state.title, states.includes(state.name), flip("states", states, state.name)))),
            under("on", "states") ?? problem("on") ? h("p", { class: "field-problem" }, under("on", "states") ?? problem("on")) : null,
          )
        : null,
      event === "day"
        ? [
            labeled(id("ngay"), "So với ngày ở trường", selectInput(id("ngay"), field, momentFields(entity).map((other) => ({ value: other.name, title: other.title })), (value) => put({ field: value })), { problem: under("on", "field") }),
            labeled(
              id("truoc"),
              "Trước hay sau",
              h(
                "div",
                { class: "pair" },
                selectInput(id("truoc"), side, BEFORE, (value) => put({ days: { before: -(Math.abs(days) || 1), same: 0, after: Math.abs(days) || 1 }[value] })),
                side === "same" ? null : textInput(id("so-ngay"), numberText(Math.abs(days)), (typed) => put({ days: (side === "before" ? -1 : 1) * (numberOf(typed) || 1) }, "so-ngay"), { inputmode: "numeric", "aria-label": "Số ngày", onblur: refresh }),
              ),
              { hint: side === "same" ? null : "Số ngày." },
            ),
            clockInput,
          ]
        : null,
      event === "schedule"
        ? [
            labeled(
              id("chu-ky"),
              "Lặp lại",
              selectInput(id("chu-ky"), every, CYCLES, (value) =>
                change((target) => {
                  target.on.every = value;
                  delete target.on.on_day;
                  if (value !== "day") {
                    target.on.on_day = 1;
                  }
                }),
              ),
            ),
            every === "week" ? labeled(id("thu"), "Vào", selectInput(id("thu"), String(day), WEEK.map((name, place) => ({ value: String(place + 1), title: name })), (value) => put({ on_day: Number(value) }))) : null,
            every === "month" ? labeled(id("ngay-thang"), "Vào", selectInput(id("ngay-thang"), String(day), MONTH_DAYS, (value) => put({ on_day: Number(value) }))) : null,
            clockInput,
            h(
              "div",
              { class: "field field-wide" },
              tick(
                id("mot-lan"),
                "Chạy một lần, không theo từng dòng",
                item.on.once,
                (checked) =>
                  change((target) => {
                    if (checked) {
                      target.on.once = true;
                      delete target.when;
                    } else {
                      delete target.on.once;
                    }
                  }),
                "Mặc định là chạy cho mỗi dòng đạt điều kiện, ví dụ nhắc từng phiếu chưa trả.",
              ),
            ),
          ]
        : null,
    ];
  }

  function wordsInput(place, key, title, { rows = 1, needed = false } = {}) {
    const box = id("viec", place, key);
    const doing = item.do[place];
    const shown = typing.id === box ? typing.text : shownText(doing[key], operands);
    const usable = rowless ? [] : operands.filter((operand) => !["file"].includes(kindOf(operand.entity, operand.field, editor.kinds)) || operand.name.indexOf(".") < 0);
    const type = (event) => {
      Object.assign(typing, { id: box, text: event.target.value });
      change((target) => (target.do[place][key] = storedText(typing.text, operands)), `${place}-${key}`);
    };
    const leave = () => {
      typing.id = null;
      change((target) => {
        if (!target.do[place][key]?.trim() && key === "body") {
          delete target.do[place][key];
        }
      }, `${place}-${key}`);
      refresh();
    };
    const insert = (name) => {
      const area = document.getElementById(box);
      area.focus();
      area.setRangeText(`[${name}]`, area.selectionStart, area.selectionEnd, "end");
      area.dispatchEvent(new Event("input"));
    };
    const common = { id: box, class: "input", spellcheck: "false", autocomplete: "off", oninput: type, onblur: leave };
    const input = rows > 1 ? h("textarea", { ...common, rows: String(rows), maxlength: "2000" }, shown) : h("input", { ...common, type: "text", maxlength: "200", value: shown });
    const chips = usable.length > 0 ? h("div", { class: "chips" }, usable.slice(0, 24).map((operand) => h("button", { type: "button", class: "chip", onmousedown: (event) => event.preventDefault(), onclick: () => insert(operand.title) }, operand.title))) : null;
    return [labeled(box, title, input, { wide: true, needed, problem: problem("do", place, key) ?? (key === "title" ? problem("do", place) : null) }), chips && h("div", { class: "field field-wide words", "data-key": `${box}-chen` }, h("span", { class: "field-hint" }, "Chèn giá trị của trường:"), chips)];
  }

  function notifyInputs(doing, place) {
    const choices = receiverChoices(editor.manifest, entity, { rowless });
    const put = (edit) => change((target) => edit(target.do[place]));
    return [
      h(
        "div",
        { class: "field field-wide", "data-key": id("viec", place, "nhan") },
        h("span", { class: "field-label" }, "Người nhận"),
        h(
          "ol",
          { class: "doers" },
          (doing.to ?? []).map((to, order) =>
            h(
              "li",
              { "data-key": id("viec", place, "nhan", order) },
              selectInput(id("viec", place, "nhan", order), valueOfReceiver(to), choices, (value) => put((target) => (target.to[order] = receiverFrom(value))), { "aria-label": `Người nhận ${order + 1}` }),
              h("button", { type: "button", class: "icon-button small", "aria-label": "Bỏ người nhận này", onclick: () => put((target) => target.to.splice(order, 1)) }, icon("close")),
            ),
          ),
        ),
        under("do", place, "to") ? h("p", { class: "field-problem" }, under("do", place, "to")) : null,
        button("Thêm người nhận", () => put((target) => (target.to = [...(target.to ?? []), receiverFrom(choices[0].value)])), { kind: "secondary", symbol: "plus", disabled: (doing.to ?? []).length >= MOST_RECEIVERS }),
      ),
      wordsInput(place, "title", "Tiêu đề", { needed: true }),
      wordsInput(place, "body", "Nội dung", { rows: 3 }),
      h(
        "div",
        { class: "field field-wide flow-ticks field-ticks" },
        tick(id("viec", place, "email"), "Gửi cả qua email", doing.email, (checked) => put((target) => (checked ? (target.email = true) : delete target.email)), "Tới địa chỉ email của tài khoản. Hệ thống cần cấu hình SMTP."),
        tick(id("viec", place, "nhom"), "Gửi cả vào nhóm Telegram", doing.group, (checked) => put((target) => (checked ? (target.group = true) : delete target.group)), "Nhóm chung đã cấu hình cho hệ thống."),
      ),
    ];
  }

  function doingInputs(doing, place) {
    const put = (edit, key = null) => change((target, owner, manifest) => edit(target.do[place], owner, manifest), key && `${place}-${key}`);
    const wrong = (...path) => under("do", place, ...path);
    const given = (target) => givenRows({ id: (...parts) => id("viec", place, ...parts), editor, entity, target, values: doing.values ?? [], rowless, put, problem: (...path) => wrong("values", ...path), refresh });
    if (doing.kind === "notify") {
      return notifyInputs(doing, place);
    }
    if (doing.kind === "set") {
      const links = linkFields(entity).map((field) => ({ value: field.name, title: `${editor.manifest.entities.find((other) => other.name === field.entity)?.title} ở ${field.title}` }));
      const linked = entity.fields.find((field) => field.name === doing.link);
      const target = linked ? editor.manifest.entities.find((other) => other.name === linked.entity) : entity;
      return [
        links.length > 0
          ? labeled(id("viec", place, "dong"), "Đổi ở", selectInput(id("viec", place, "dong"), doing.link ?? "", [HERE, ...links], (value) => put((step) => {
              step.values = [];
              if (value) {
                step.link = value;
              } else {
                delete step.link;
              }
            })), { problem: wrong("link") })
          : null,
        given(target),
      ];
    }
    if (doing.kind === "add") {
      const tables = tablesToFill(editor.manifest);
      return [
        labeled(id("viec", place, "bang"), "Bảng nhận dòng mới", selectInput(id("viec", place, "bang"), doing.table, tables.map((table) => ({ value: table.name, title: table.title })), (value) => put((step, owner, manifest) => {
          step.table = value;
          step.values = startValues(manifest, owner, manifest.entities.find((other) => other.name === value));
        })), { problem: wrong("table") }),
        given(tables.find((table) => table.name === doing.table)),
      ];
    }
    const actions = (entity.workflow?.actions ?? []).filter((action) => action.title).map((action) => ({ value: action.name, title: action.title }));
    return labeled(id("viec", place, "hanh-dong"), "Hành động", selectInput(id("viec", place, "hanh-dong"), doing.action, actions, (value) => put((step) => (step.action = value))), { problem: wrong("action"), hint: "Dòng ở trạng thái khác thì bỏ qua." });
  }

  function doingRow(doing, place) {
    return h(
      "li",
      { class: "doing", "data-key": id("viec", place) },
      h(
        "div",
        { class: "doing-head" },
        h("strong", {}, `${place + 1}. ${DOINGS.find((option) => option.kind === doing.kind).title}`),
        h("button", { type: "button", class: "icon-button small", "aria-label": "Chuyển lên", disabled: place === 0, onclick: () => change((target) => moved(target.do, place, place - 1)) }, icon("up")),
        h("button", { type: "button", class: "icon-button small", "aria-label": "Bỏ việc này", disabled: item.do.length === 1, onclick: () => change((target) => target.do.splice(place, 1)) }, icon("trash")),
      ),
      h("div", { class: "fields" }, doingInputs(doing, place)),
      problem("do", place) && doing.kind !== "notify" ? h("p", { class: "field-problem" }, problem("do", place)) : null,
    );
  }

  function details() {
    const offered = DOINGS.filter((option) => (!option.flow || entity.workflow) && (!rowless || option.kind === "notify" || option.kind === "add"));
    return h(
      "div",
      { class: "field-editor" },
      h(
        "div",
        { class: "fields" },
        labeled(id("ten"), "Tên việc tự động", textInput(id("ten"), item.title, (typed) => change((target, owner) => retitleAutomation(owner, live, target, typed), "ten"), { maxlength: "100", placeholder: "Ví dụ: Báo quản lý khi thiết bị hỏng", onblur: refresh }), { needed: true, wide: true, problem: problem("title") ?? problem("name") }),
        momentInputs(),
        rowless
          ? null
          : h(
              "div",
              { class: "field field-wide", "data-key": id("dieu-kien") },
              h("span", { class: "field-label" }, "Chỉ chạy với dòng"),
              item.when?.length ? null : h("p", { class: "field-hint condition-none" }, "Mọi dòng."),
              conditionList({
                id: id("dieu-kien"),
                conditions: item.when ?? [],
                operands,
                kinds: editor.kinds,
                change: (edit, key) =>
                  change((target) => {
                    target.when ??= [];
                    edit(target.when);
                    if (target.when.length === 0) {
                      delete target.when;
                    }
                  }, key),
                problemOf: (place) => under("when", place),
                refresh,
              }),
            ),
      ),
      h("h4", { class: "doing-title" }, "Các việc cần làm, theo thứ tự"),
      h("ol", { class: "doings" }, item.do.map(doingRow)),
      item.do.length < DOING_LIMIT ? h("div", { class: "type-choices" }, h("p", { class: "muted" }, "Thêm việc:"), h("ul", {}, offered.map(({ kind, title, about }) => h("li", {}, h("button", { type: "button", class: "type-choice", onclick: () => change((target, owner, manifest) => target.do.push(firstDoing(manifest, owner, kind))) }, h("strong", {}, title), h("span", {}, about)))))) : null,
      h("div", { class: "actions" }, button("Xóa việc tự động", () => {
        editor.openedStep = null;
        change((target, owner) => dropAutomation(owner, target));
      }, { kind: "danger-line", symbol: "trash" })),
    );
  }

  return h(
    "li",
    { class: opened ? "field-row opened" : "field-row", "data-key": `automations-${index}` },
    h(
      "div",
      { class: "field-line" },
      h(
        "button",
        { type: "button", class: "field-open rule-open", "aria-expanded": String(opened), onclick: toggle },
        h("span", { class: "field-title" }, h("strong", {}, item.title || "Việc chưa có tên"), h("span", { class: "flow-sentence" }, sentence(editor.manifest, entity, item))),
        h("span", { class: "field-tags" }, item.when?.length ? h("span", { class: "tag tag-gray" }, "Có điều kiện") : null, under() ? h("span", { class: "tag tag-red" }, "Cần sửa") : null),
        icon(opened ? "up" : "down"),
      ),
    ),
    opened ? details() : null,
  );
}
