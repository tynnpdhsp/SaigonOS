// SPDX-License-Identifier: Apache-2.0
import { ask } from "../../../shared/js/components/dialog.js";
import { h } from "../../../shared/js/components/dom.js";
import { labeled, selectInput } from "../../../shared/js/components/labeled.js";
import { link } from "../../../shared/js/components/link.js";
import { notice } from "../../../shared/js/components/notice.js";
import { panel, tag } from "../../../shared/js/components/panel.js";
import { explained } from "../../../shared/js/utils/errors.js";
import { inner } from "../../../shared/js/utils/names.js";
import { actionDialog, saidAfter } from "../components/action.js";
import { filterBar } from "../components/filterbar.js";
import { columnsIn } from "../components/rowtable.js";
import { grouped } from "../services/figures.js";
import { listRows, patchRow, turnsOf } from "../services/rows.js";
import { titleOn } from "../utils/cells.js";
import { STATE } from "../utils/flow.js";
import { limitsFor, NOTHING } from "../utils/groups.js";
import { shown } from "../utils/values.js";
import { sortOf } from "./list.js";

const CARDS = 30;
const TARGET = "chuyen-sang";

// Chỉ hiện các cột mà bộ lọc của màn hình cho phép có dòng
function keysOf(entity, screen, counts) {
  const { field: name } = screen.by;
  const limits = screen.where.filter(({ field }) => field === name);
  const choices = entity.shown(name).choices.filter(({ value }) => limits.every(({ op, value: wanted }) => (op === "=" ? [wanted].flat().includes(value) : op !== "!=" || ![wanted].flat().includes(value))));
  return [...choices, ...(counts.has(null) ? [{ value: null, title: NOTHING, color: "gray" }] : [])];
}

export async function boardScreen(context) {
  const { model, entity, screen, asked, kept, words, filters, signal } = context;
  const { by } = screen;
  const field = entity.shown(by.field);
  const flowing = by.field === STATE;
  const columns = columnsIn(entity, kept.columns?.length > 0 ? kept.columns : screen.columns).slice(1).filter((item) => item.name !== by.field);
  const sort = asked.sort.length > 0 ? asked.sort : sortOf(screen);
  const said = h("div");
  const area = h("div", { class: "board" });
  const total = h("span");
  let held = null;

  const movable = (row) => (flowing ? !entity.flow.state(row[STATE])?.end || entity.can("read", row) : entity.edits(field) && entity.can("update", row));
  const tell = (kind, message) => said.replaceChildren(notice(kind, message));

  async function change(row, key) {
    if (!flowing) {
      await patchRow(entity, row, { [field.name]: key });
      await load();
      return;
    }
    const turns = await turnsOf(entity, row.id, signal);
    const turn = turns.actions.find(({ name }) => entity.flow.action(name).to === key);
    const title = entity.flow.state(key).title;
    if (!turn) {
      tell("warning", `Bạn không chuyển được ${entity.mention(row)} sang ${title}.`);
      return;
    }
    const action = entity.flow.action(turn.name);
    const found = await actionDialog(model, entity, row, action, turn.person);
    if (found) {
      tell("success", saidAfter(entity, action, found.value));
      await load();
    }
  }

  const move = (row, key) => {
    said.replaceChildren();
    return change(row, key).catch((error) => tell("error", explained(error, model, entity).text));
  };

  // Kéo thả không dùng được trên màn hình cảm ứng và bàn phím, nên mỗi thẻ có thêm nút Chuyển
  async function choose(row, keys) {
    const others = keys.filter(({ value }) => value !== (row[field.name] ?? null) && (value !== null || !field.required));
    const turns = flowing ? await turnsOf(entity, row.id, signal) : null;
    const open = turns ? others.filter(({ value }) => turns.actions.some(({ name }) => entity.flow.action(name).to === value)) : others;
    if (open.length === 0) {
      tell("warning", `${entity.nameOf(row)} chưa chuyển được sang cột nào.`);
      return;
    }
    const input = selectInput(TARGET, String(open[0].value ?? ""), open.map(({ value, title }) => ({ value: value ?? "", title })), () => {});
    const found = await ask({
      title: `Chuyển ${entity.mention(row)}`,
      body: labeled(TARGET, "Sang cột", input, { wide: true }),
      action: "Chuyển",
      async work(done) {
        done(input.value || null);
        return null;
      },
    });
    if (found) {
      await move(row, found.value);
    }
  }

  function card(row, keys) {
    const may = movable(row);
    return h(
      "li",
      {
        class: "board-card",
        draggable: may ? "true" : null,
        ondragstart: (event) => {
          held = row;
          event.dataTransfer.effectAllowed = "move";
          event.dataTransfer.setData("text/plain", entity.nameOf(row));
        },
        ondragend: () => (held = null),
      },
      h("div", { class: "board-name" }, link(entity.pathOf(row), titleOn(model, entity, screen, row))),
      columns.map((item) => {
        const value = shown(model, item, row);
        return value === null ? null : h("div", { class: "board-line" }, h("span", { class: "muted" }, `${item.title}: `), value);
      }),
      may ? h("button", { type: "button", class: "text-button board-move", onclick: () => choose(row, keys) }, "Chuyển") : null,
    );
  }

  function columnOf({ value, title, color, count, rows }, keys) {
    const list = h("ol", { class: "board-list" }, rows.map((row) => card(row, keys)));
    const node = h(
      "section",
      {
        class: "board-column",
        "aria-label": title,
        ondragover: (event) => {
          if (held && (held[field.name] ?? null) !== value) {
            event.preventDefault();
            node.classList.add("over");
          }
        },
        ondragleave: (event) => node.contains(event.relatedTarget) || node.classList.remove("over"),
        ondrop: (event) => {
          event.preventDefault();
          node.classList.remove("over");
          const row = held;
          held = null;
          move(row, value);
        },
      },
      h("h3", { class: "board-head" }, tag(title, color ?? "gray"), h("span", { class: "muted number" }, String(count))),
      list,
      count > rows.length ? more({ value, count, rows }, list, keys) : null,
    );
    return node;
  }

  function more({ value, count, rows }, list, keys) {
    let page = 1;
    const press = async ({ target }) => {
      page += 1;
      const found = await listRows(model, entity, { words, filters: [...filters, ...limitsFor(entity, by, value)], sort, page, size: CARDS }, signal);
      list.append(...found.rows.map((row) => card(row, keys)));
      target.hidden = page * CARDS >= count;
    };
    return h("button", { type: "button", class: "text-button board-more", onclick: press }, `Xem thêm trong ${count - rows.length} dòng`);
  }

  async function load() {
    const { groups } = await grouped(model, entity, { words, filters, by: [by] }, signal);
    const counts = new Map(groups.map(({ keys, values }) => [keys[0], values[0]]));
    const keys = keysOf(entity, screen, counts);
    const found = await Promise.all(
      keys.map(async (key) => {
        const count = counts.get(key.value) ?? 0;
        const limits = [...filters, ...limitsFor(entity, by, key.value)];
        return { ...key, count, rows: count > 0 ? (await listRows(model, entity, { words, filters: limits, sort, size: CARDS }, signal)).rows : [] };
      }),
    );
    total.textContent = `${found.reduce((sum, { count }) => sum + count, 0)} ${inner(entity.title)}`;
    area.replaceChildren(...found.map((column) => columnOf(column, keys)));
  }

  const [bar] = await Promise.all([filterBar(context), load()]);
  return { tools: [], content: [panel(total, [bar.chips, h("div", { class: "board-said" }, said), area], { tools: bar.tools, flush: true })] };
}
