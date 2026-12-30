// SPDX-License-Identifier: Apache-2.0
import { ask, confirm } from "../../../shared/js/components/dialog.js";
import { h, icon } from "../../../shared/js/components/dom.js";
import { labeled, selectInput } from "../../../shared/js/components/labeled.js";
import { button } from "../../../shared/js/components/link.js";
import { inner } from "../../../shared/js/utils/names.js";
import { figures } from "../services/rows.js";
import { keepSettings } from "../services/settings.js";
import { queryFor } from "../utils/asked.js";
import { choicesOf } from "../utils/groups.js";
import { limitTitle, sameLimit } from "../utils/limits.js";
import { nameOf } from "../utils/model.js";
import { limitDialog } from "./limitdialog.js";

const QUICK = 3;
const MOST_SAVED = 20;
const SEARCHED = new Set(["text", "code"]);
const NAME = "ten-bo-loc";

function quickFields(entity, screen) {
  const fixed = new Set(screen.where.filter(({ op, value }) => op === "=" && !Array.isArray(value)).map(({ field }) => field));
  return [entity.flow?.field, ...entity.fields].filter((field) => field && choicesOf(field) && !fixed.has(field.name)).slice(0, QUICK);
}

function quickSelect(field, limits, open) {
  const current = limits.find(([name, op]) => name === field.name && op === "eq");
  const items = [{ value: "", title: `${field.title}: tất cả` }, ...choicesOf(field).map((choice) => ({ value: String(choice.value), title: `${field.title}: ${choice.title}` }))];
  return selectInput(`loc-${field.name}`, String(current?.[2] ?? ""), items, (value) => {
    const others = limits.filter((limit) => limit !== current);
    open({ limits: value ? [...others, [field.name, "eq", value]] : others });
  }, { "aria-label": field.title });
}

function searchBox(entity, asked, open) {
  const name = inner(entity.title);
  const input = h("input", { type: "search", name: "tim", value: asked.search, placeholder: "Tìm kiếm", "aria-label": `Tìm ${name}` });
  return h(
    "form",
    {
      class: "search",
      role: "search",
      onsubmit: (event) => {
        event.preventDefault();
        open({ search: input.value.trim() });
      },
    },
    input,
  );
}

async function namesFor(entity, limits, signal) {
  const found = {};
  await Promise.all(
    limits.map(async ([name, op, value]) => {
      const field = entity.shown(name);
      if (op !== "eq" || value === "me" || (field.type !== "person" && !field.entity)) {
        return;
      }
      const target = field.entity && entity.model.entity(field.entity);
      const place = target ? { entity: target, filters: [["id", "eq", value]], field: target.label } : { entity, filters: [[name, "eq", value]], field: nameOf(field) };
      const [row] = place.field === "id" ? [[null]] : await figures(place.entity, { filters: place.filters, take: [{ take: "max", field: place.field }] }, signal).catch(() => [[null]]);
      found[`${name}.${value}`] = row?.[0] ?? null;
    }),
  );
  return (name, value) => found[`${name}.${value}`];
}

// Hàng bộ lọc ở đầu mỗi màn hình và các bộ lọc đang dùng
export async function filterBar({ model, entity, screen, asked, kept, open, go, signal }, extra = []) {
  const saved = kept.filters ?? [];
  const quick = quickFields(entity, screen);
  const isQuick = ([name, op]) => op === "eq" && quick.some((field) => field.name === name);
  const more = asked.limits.filter((limit) => !isQuick(limit));
  const nameFor = await namesFor(entity, more, signal);
  const query = queryFor(entity, { ...asked, page: 1, day: null, span: null });
  query.delete("man");
  const current = query.toString();

  async function add() {
    const limits = await limitDialog(entity);
    if (limits.length > 0) {
      open({ limits: [...asked.limits.filter((limit) => !limits.some((other) => sameLimit(limit, other))), ...limits] });
    }
  }

  async function save() {
    const input = h("input", { id: NAME, type: "text", class: "input", maxlength: "100", autocomplete: "off" });
    await ask({
      title: "Lưu bộ lọc",
      body: labeled(NAME, "Tên bộ lọc", input, { wide: true, hint: "Chỉ bạn thấy bộ lọc này." }),
      action: "Lưu",
      async work() {
        const title = input.value.trim();
        if (!title) {
          return "Hãy nhập tên.";
        }
        await keepSettings(entity, screen, { filters: [...saved.filter((item) => item.title !== title), { title, query: current }] });
        open({});
        return null;
      },
    });
  }

  async function drop() {
    const item = saved.find((other) => other.query === current);
    if (await confirm({ title: `Xóa bộ lọc ${item.title}?`, text: "Dữ liệu không thay đổi, chỉ bộ lọc đã lưu bị xóa.", action: "Xóa", cancel: "Không xóa" })) {
      await keepSettings(entity, screen, { filters: saved.filter((other) => other !== item) });
      open({});
    }
  }

  function use(value) {
    const chosen = new URLSearchParams(value);
    const place = queryFor(entity, { screen, day: asked.day, span: asked.span });
    place.forEach((item, key) => chosen.set(key, item));
    go(`${entity.path()}${chosen.size > 0 ? `?${chosen}` : ""}`);
  }

  const known = saved.some((item) => item.query === current);
  const mine = saved.length > 0 ? selectInput("bo-loc-luu", known ? current : "", [{ value: "", title: "Bộ lọc của tôi" }, ...saved.map((item) => ({ value: item.query, title: item.title }))], use, { "aria-label": "Bộ lọc của tôi" }) : null;
  const tools = h(
    "div",
    { class: "toolbar screen-tools" },
    mine,
    quick.map((field) => quickSelect(field, asked.limits, open)),
    entity.fields.some((field) => SEARCHED.has(field.type)) ? searchBox(entity, asked, open) : null,
    button("Bộ lọc", add, { kind: "secondary", symbol: "plus" }),
    extra,
  );
  const changed = current !== "" && !known && saved.length < MOST_SAVED;
  const chips =
    more.length > 0 || changed || known
      ? h(
          "div",
          { class: "limits" },
          more.map((limit) => {
            const title = limitTitle(entity, limit, nameFor);
            return h("span", { class: "limit" }, title, h("button", { type: "button", class: "icon-button small", "aria-label": `Bỏ bộ lọc ${title}`, onclick: () => open({ limits: asked.limits.filter((item) => item !== limit) }) }, icon("close")));
          }),
          changed ? h("button", { type: "button", class: "text-button", onclick: save }, "Lưu bộ lọc này") : null,
          known ? h("button", { type: "button", class: "text-button", onclick: drop }, "Xóa bộ lọc đã lưu") : null,
          current ? h("button", { type: "button", class: "text-button", onclick: () => open({ limits: [], search: "", sort: [], from: null, to: null }) }, "Bỏ hết") : null,
        )
      : null;
  return { tools, chips, narrowed: asked.limits.length > 0 || asked.search !== "", model };
}
