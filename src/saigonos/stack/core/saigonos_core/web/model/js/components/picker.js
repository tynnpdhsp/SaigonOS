// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";
import { options } from "../services/rows.js";

const PAUSE = 250;

export function picker(target, id, start, columns) {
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
    placeholder: target.can("read") ? "Gõ để tìm" : "Không có quyền xem",
    disabled: !target.can("read"),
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
    chosen = row && { id: row.id, name: target.fullNameOf(row), row };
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
              target.nameOf(row),
              target.codeOf(row) === null ? null : h("span", { class: "code" }, String(target.codeOf(row))),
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
      const rows = await options(target, typed, columns, signal);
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
  };
}
