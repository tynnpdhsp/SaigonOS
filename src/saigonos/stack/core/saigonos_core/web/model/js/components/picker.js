// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../shared/js/components/dom.js";
import { options, people } from "../services/rows.js";

const PAUSE = 250;

export const rowsOf = (target, columns) => ({
  open: target.can("read"),
  find: (typed, signal) => options(target, typed, columns, signal),
  titleOf: (row) => target.nameOf(row),
  noteOf: (row) => target.codeOf(row),
  nameOf: (row) => target.fullNameOf(row),
});

export const peopleOf = (entity, field) => ({
  open: true,
  find: (typed, signal) => people(entity, field, typed, signal),
  titleOf: (person) => person.full_name,
  noteOf: (person) => person.unit,
  nameOf: (person) => person.full_name,
});

export function picker(source, id, start) {
  let chosen = start;
  let shown = [];
  let active = -1;
  let timer = null;
  let asking = new AbortController();
  const input = h("input", {
    id,
    type: "text",
    class: "input",
    role: "combobox",
    autocomplete: "off",
    spellcheck: "false",
    placeholder: source.open ? "Gõ để tìm" : "Không có quyền xem",
    disabled: !source.open,
    value: chosen?.name ?? "",
    "aria-autocomplete": "list",
    "aria-controls": `${id}-list`,
    "aria-expanded": "false",
  });
  const list = h("ul", { id: `${id}-list`, class: "options", role: "listbox", hidden: true });

  function close() {
    clearTimeout(timer);
    asking.abort();
    list.hidden = true;
    active = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }

  function mark(index) {
    active = index;
    [...list.children].forEach((item, place) => item.setAttribute("aria-selected", String(place === index)));
    const item = list.children[index];
    item?.scrollIntoView({ block: "nearest" });
    input.setAttribute("aria-activedescendant", item?.id ?? "");
  }

  function choose(row) {
    chosen = row && { id: row.id, name: source.nameOf(row), row };
    input.value = chosen?.name ?? "";
    close();
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function draw(rows) {
    shown = rows;
    list.replaceChildren(
      ...(rows.length > 0
        ? rows.map((row, index) =>
            h(
              "li",
              { id: `${id}-${index}`, role: "option", "aria-selected": "false", onmousedown: (event) => pick(event, row) },
              source.titleOf(row),
              source.noteOf(row) === null ? null : h("span", { class: "code" }, String(source.noteOf(row))),
            ),
          )
        : [h("li", { class: "options-empty" }, "Không tìm thấy.")]),
    );
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
  }

  function pick(event, row) {
    event.preventDefault();
    choose(row);
  }

  async function ask(typed) {
    asking.abort();
    asking = new AbortController();
    const { signal } = asking;
    try {
      const rows = await source.find(typed, signal);
      if (!signal.aborted) {
        active = -1;
        draw(rows);
      }
    } catch (error) {
      if (error.name !== "AbortError") {
        list.replaceChildren(h("li", { class: "options-empty" }, error.message));
        list.hidden = false;
      }
    }
  }

  function typedText() {
    const text = input.value.trim();
    return text === chosen?.name ? "" : text;
  }

  input.addEventListener("focus", () => ask(typedText()));
  input.addEventListener("click", () => list.hidden && ask(typedText()));
  input.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => ask(typedText()), PAUSE);
  });
  input.addEventListener("blur", () => {
    if (input.value.trim() === "" && chosen) {
      chosen = null;
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }
    input.value = chosen?.name ?? "";
    close();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      close();
    } else if (event.key === "Enter" && !list.hidden) {
      event.preventDefault();
      if (shown[active]) {
        choose(shown[active]);
      }
    } else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && !list.hidden && shown.length > 0) {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      mark((active + step + shown.length) % shown.length);
    }
  });
  return {
    input,
    node: h("div", { class: "picker" }, input, list),
    read: () => chosen?.id ?? null,
    linked: () => (chosen ? chosen.row : null),
    clear() {
      chosen = null;
      input.value = "";
    },
  };
}

export function manyPicker(source, id, start) {
  let people = start ?? [];
  const one = picker(source, id, null);
  const list = h("ul", { class: "chips" });
  const node = h("div", { class: "many" }, list, one.node);

  function draw() {
    list.replaceChildren(
      ...people.map((person) =>
        h("li", {}, person.name, h("button", { type: "button", class: "icon-button small", "aria-label": `Bỏ ${person.name}`, onclick: () => drop(person) }, icon("close"))),
      ),
    );
    list.hidden = people.length === 0;
  }

  function changed() {
    draw();
    node.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function drop(person) {
    people = people.filter((item) => item !== person);
    changed();
  }

  one.node.addEventListener("change", (event) => {
    const found = one.linked();
    if (found) {
      event.stopPropagation();
      people = people.some((person) => person.id === found.id) ? people : [...people, { id: found.id, name: source.nameOf(found) }];
      one.clear();
      changed();
    }
  });
  draw();
  return {
    input: one.input,
    node,
    read: () => (people.length > 0 ? people.map((person) => person.id) : null),
    linked: () => (people.length > 0 ? { full_name: people.map((person) => person.name).join(", ") } : null),
  };
}
