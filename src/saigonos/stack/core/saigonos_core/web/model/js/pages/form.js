// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { button } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel } from "../../../shared/js/components/panel.js";
import { control } from "../components/fields.js";
import { createRow, rowOf, updateRow } from "../services/rows.js";
import { explained } from "../utils/errors.js";
import { alias, inner } from "../utils/model.js";

const NOT_ALLOWED = "Tài khoản không có quyền sửa dữ liệu này.";
const WRONG = "Có ô chưa đúng. Hãy xem lời nhắc dưới từng ô.";

function formPage({ entity, go }, { controls, title, back, store }) {
  const problem = h("div");
  const save = h("button", { type: "submit", class: "button" }, "Lưu");
  const form = h(
    "form",
    { novalidate: true },
    problem,
    panel(
      "Thông tin",
      [
        h("div", { class: "fields" }, controls.map((item) => item.node)),
        controls.some((item) => item.field.required) ? h("p", { class: "field-note" }, "Ô có dấu * phải có giá trị.") : null,
      ],
    ),
    h("div", { class: "actions" }, save, entity.can("read") ? button("Hủy", () => go(back[0]), { kind: "secondary" }) : null),
  );

  async function submit() {
    const found = controls.map((item) => [item, item.read()]);
    const wrong = found.find(([, result]) => !result.ok);
    if (wrong) {
      problem.replaceChildren(notice("error", WRONG));
      wrong[0].focus();
      return;
    }
    problem.replaceChildren();
    save.disabled = true;
    try {
      await store(Object.fromEntries(found.map(([item, result]) => [item.field.name, result.value])));
    } catch (error) {
      const { field, text } = store.explain(error);
      const place = field && controls.find((item) => item.field === field);
      if (place) {
        place.fail(text);
        place.focus();
      }
      problem.replaceChildren(notice("error", place ? WRONG : text));
    } finally {
      save.disabled = false;
    }
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    submit();
  });
  return { title, back: entity.can("read") ? back : null, content: [form] };
}

async function startOf(model, field, query, signal) {
  const id = field.entity && query.get(field.name);
  if (!id || !/^[0-9]+$/.test(id)) {
    return null;
  }
  const target = model.entity(field.entity);
  const row = await rowOf(model, target, id, signal);
  return { id: row.id, name: target.nameOf(row) };
}

export async function newPage(context) {
  const { model, entity, query, signal, go } = context;
  if (!entity.can("create")) {
    throw new Error("Tài khoản không có quyền thêm dữ liệu.");
  }
  const starts = await Promise.all(entity.fields.map((field) => startOf(model, field, query, signal)));
  const controls = entity.fields.map((field, index) => control(model, field, field.default ?? null, starts[index]));
  const name = inner(entity.title);

  async function store(values) {
    const id = await createRow(entity, values);
    go(id === null ? entity.path("them") : entity.path(id), `Đã thêm ${name}.`);
  }
  store.explain = (error) => explained(error, model, entity);
  return formPage(context, { controls, title: `Thêm ${name}`, back: [entity.path(), entity.title], store });
}

export async function editPage(context) {
  const { model, entity, id, signal, go } = context;
  const row = await rowOf(model, entity, id, signal);
  if (!entity.can("update", row)) {
    throw new Error(NOT_ALLOWED);
  }
  const name = entity.nameOf(row);
  const controls = entity.fields.map((field) => {
    const found = field.entity && row[alias(field)];
    const linked = row[field.name] === null || !field.entity ? null : { id: row[field.name], name: model.entity(field.entity).nameOf(found || { id: row[field.name] }) };
    return control(model, field, row[field.name], linked);
  });

  async function store(values) {
    const changed = Object.entries(values).filter(([key, value]) => !same(value, row[key]));
    if (changed.length > 0) {
      await updateRow(entity, row, Object.fromEntries(changed));
    }
    go(entity.path(id), changed.length > 0 ? "Đã lưu thay đổi." : null);
  }
  store.explain = (error) => explained(error, model, entity);
  return formPage(context, { controls, title: `Sửa ${name}`, back: [entity.path(id), name], store });
}

function same(typed, stored) {
  if (typed === stored) {
    return true;
  }
  const times = typeof typed === "string" && typeof stored === "string" && typed.includes("T") && stored.includes("T");
  return times && toMinute(typed) === toMinute(stored);
}

const toMinute = (value) => Math.floor(new Date(value).getTime() / 60_000);
