// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { dayIn, dayText } from "../../../shared/js/utils/days.js";
import { explained, said } from "../../../shared/js/utils/errors.js";
import { fromLocal } from "../../../shared/js/utils/format.js";
import { inner } from "../../../shared/js/utils/names.js";
import { linesForm } from "../components/lines.js";
import { rowForm } from "../components/rowform.js";
import { act, createRow, linesOf, rowOf, updateRow } from "../services/rows.js";
import { STATE } from "../utils/flow.js";
import { same, takenFrom } from "../utils/figures.js";
import { layoutOf } from "../utils/layout.js";
import { isComputed } from "../utils/model.js";

const NOT_ALLOWED = "Tài khoản không có quyền sửa dữ liệu này.";
const WRONG = "Có ô chưa đúng. Hãy xem lời nhắc dưới từng ô.";

const seenOnNew = (entity) => (field) =>
  field.type !== "code" && (field.type !== "rollup" || entity.parts.includes(field.rollup.table)) && (isComputed(field) || entity.edits(field));

export function formPage({ model, entity, go }, { row = null, lines = [], starts = {}, given = {}, title, back, store, action = "Lưu" }) {
  const { groups, parts } = layoutOf(entity);
  let taken = {};
  const form = rowForm(entity, {
    row,
    starts,
    given,
    taken: (field) => (entity.parts.includes(field.rollup.table) ? takenFrom(field, taken[field.rollup.table] ?? []) : (row?.[field.name] ?? null)),
  });
  const tables = parts.map(({ part, totals }, index) => linesForm(part, lines[index] ?? [], totals.map((field) => form.nodeOf(field)), refresh));
  if (!row) {
    tables.forEach((table) => table.add());
  }
  const shown = row ? groups : groups.map((group) => ({ ...group, fields: group.fields.filter(seenOnNew(entity)) }));
  const panels = shown
    .filter(({ fields }) => fields.length > 0)
    .map((group) => ({ fields: group.fields, node: panel(group.title, h("div", { class: "fields" }, group.fields.map((field) => form.nodeOf(field)))) }));
  const problem = h("div");
  const sending = entity.flow?.sending(row?.[STATE] ?? entity.flow.first.name) ?? null;
  const save = h("button", { type: "submit", class: sending ? "button button-secondary" : "button" }, action);
  const send = sending ? h("button", { type: "submit", class: "button", value: "gui" }, `Lưu và ${inner(sending.title)}`) : null;
  const needed = [entity, ...entity.lines.map((part) => part.blank)].some((item) => item.fields.some((field) => field.required));
  const node = h(
    "form",
    { novalidate: true, oninput: refresh, onchange: refresh },
    problem,
    panels.map((item) => item.node),
    tables.map((item) => item.node),
    needed ? h("p", { class: "field-note form-note" }, "Ô có dấu * phải có giá trị.") : null,
    h("div", { class: "actions" }, send, save, entity.can("read") ? button("Hủy", () => go(back[0]), { kind: "secondary" }) : null),
  );

  function refresh() {
    taken = Object.fromEntries(tables.map((table) => [table.part.name, table.refresh()]));
    form.refresh();
    panels.forEach((item) => {
      item.node.hidden = item.fields.every((field) => form.nodeOf(field).hidden);
    });
  }

  function place(field) {
    const found = field && form.controlOf(field);
    return found && !found.node.hidden ? found : null;
  }

  async function submit(then) {
    const main = form.read();
    const rest = tables.map((table) => [table.part.name, table.read()]);
    const wrong = main.wrong ?? rest.map(([, found]) => found.wrong).find(Boolean);
    if (wrong) {
      problem.replaceChildren(notice("error", WRONG));
      wrong.focus();
      return;
    }
    problem.replaceChildren();
    [save, send].forEach((button) => button && (button.disabled = true));
    try {
      await store(main.values, Object.fromEntries(rest.map(([name, { values }]) => [name, values])), then);
    } catch (error) {
      const { field, text } = explained(error, model, entity);
      const found = place(field);
      found?.fail(text);
      problem.replaceChildren(notice("error", found ? WRONG : said(error, model, entity)));
      if (found) {
        found.focus();
      } else {
        problem.scrollIntoView({ block: "center" });
      }
    } finally {
      [save, send].forEach((button) => button && (button.disabled = false));
    }
  }

  node.addEventListener("submit", (event) => {
    event.preventDefault();
    submit(event.submitter === send ? sending : null);
  });
  refresh();
  return { title, back: entity.can("read") ? back : null, content: [node] };
}

async function startOf(model, field, query, signal) {
  const id = field.entity && query.get(field.name);
  if (!id || !/^[0-9]+$/.test(id)) {
    return [field.name, null];
  }
  const target = model.entity(field.entity);
  const row = await rowOf(model, target, id, signal);
  const chosen = { id: row.id, name: target.fullNameOf(row), row };
  return [field.name, field.many ? [chosen] : chosen];
}

// Ngày bấm trên lịch được điền sẵn vào form
function daysGiven(entity, query) {
  const days = entity.fields.filter((field) => ["date", "datetime"].includes(field.type) && dayIn(dayText(query.get(field.name) ?? "")));
  return Object.fromEntries(days.map((field) => [field.name, field.type === "date" ? query.get(field.name) : fromLocal(`${query.get(field.name)}T08:00`)]));
}

async function finish({ model, entity, go }, id, message, then) {
  if (!then || id === null) {
    go(id === null ? entity.path("them") : entity.path(id), message);
    return;
  }
  try {
    await act(entity, await rowOf(model, entity, id), then.name);
    go(entity.path(id), `${message.slice(0, -1)} và ${inner(then.title)}.`);
  } catch (error) {
    go(entity.path(id), `Đã lưu nhưng chưa ${inner(then.title)} được. ${said(error, model, entity)}`, "warning");
  }
}

export async function newPage(context) {
  const { model, query, signal } = context;
  const entity = context.entity.blank;
  if (!entity.can("create")) {
    throw new Error("Tài khoản không có quyền thêm dữ liệu.");
  }
  const starts = Object.fromEntries(await Promise.all(entity.fields.map((field) => startOf(model, field, query, signal))));
  const name = inner(entity.title);

  async function store(values, lines, then) {
    await finish(context, await createRow(entity, values, lines), `Đã thêm ${name}.`, then);
  }
  return formPage({ ...context, entity }, { starts, given: daysGiven(entity, query), title: `Thêm ${name}`, back: [entity.path(), entity.title], store });
}

export async function editPage(context) {
  const { model, entity, id, signal, go } = context;
  const [row, ...lines] = await Promise.all([rowOf(model, entity, id, signal), ...entity.lines.map((part) => linesOf(model, part, id, signal))]);
  if (!entity.can("update", row)) {
    throw new Error(NOT_ALLOWED);
  }

  async function store(values, found, then) {
    const changed = Object.entries(values).filter(([name, value]) => !same(entity.field(name), value, row[name]));
    const whole = entity.parts.length > 0;
    if (whole || changed.length > 0) {
      await updateRow(entity, row, whole ? values : Object.fromEntries(changed), found);
    }
    await finish(context, id, whole || changed.length > 0 || then ? "Đã lưu thay đổi." : null, then);
  }
  return formPage(context, { row, lines, title: `Sửa ${entity.mention(row)}`, back: [entity.path(id), entity.nameOf(row)], store });
}
