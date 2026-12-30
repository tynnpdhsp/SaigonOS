// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../shared/js/components/dom.js";

export const NATION = "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM";
export const MOTTO = "Độc lập - Tự do - Hạnh phúc";

const nation = () => [h("p", { class: "sheet-nation" }, NATION), h("p", { class: "sheet-motto" }, h("span", {}, MOTTO))];

const DRAWN = {
  head({ over, agency, number, date }) {
    const day = date ? h("p", { class: "sheet-day" }, date) : null;
    if (!agency) {
      return h("header", { class: "sheet-head sheet-head-alone" }, nation(), day);
    }
    return h(
      "header",
      { class: "sheet-head" },
      h("div", {}, over ? h("p", { class: "sheet-over" }, over) : null, h("p", { class: "sheet-agency" }, h("span", {}, agency)), number ? h("p", { class: "sheet-number" }, number) : null),
      h("div", {}, nation(), day),
    );
  },
  title: ({ text, sub }) => h("div", { class: "sheet-title" }, text.split("\n").map((line) => h("p", {}, line)), sub ? h("p", { class: "sheet-sub" }, h("span", {}, sub)) : null),
  text: ({ lines, align, bold, italic }) => h("div", { class: ["sheet-text", `sheet-${align}`, bold ? "sheet-bold" : "", italic ? "sheet-italic" : ""].filter(Boolean).join(" ") }, lines.map((line) => h("p", {}, line || "\u00a0"))),
  table: ({ headers, aligns, rows }) =>
    h(
      "table",
      { class: "sheet-table" },
      h("thead", {}, h("tr", {}, headers.map((title) => h("th", { scope: "col" }, title)))),
      h("tbody", {}, rows.map((row) => h("tr", {}, row.map((cell, index) => h("td", { class: `sheet-${aligns[index]}` }, cell))))),
    ),
  signs: ({ receivers, signs }) =>
    h(
      "div",
      { class: "sheet-signs" },
      receivers.length > 0 ? h("div", { class: "sheet-receivers" }, h("p", {}, "Nơi nhận:"), receivers.map((line) => h("p", {}, `- ${line}`))) : null,
      signs.map(({ title, note, name }) => h("div", { class: "sheet-sign" }, h("p", { class: "sheet-signer" }, title), note ? h("p", { class: "sheet-note" }, note) : null, h("p", { class: "sheet-name" }, name))),
    ),
};

export const sheetOf = ({ landscape, blocks }) => h("article", { class: landscape ? "sheet sheet-wide" : "sheet" }, blocks.map((block) => DRAWN[block.kind](block)));
