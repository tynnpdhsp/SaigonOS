// SPDX-License-Identifier: Apache-2.0
import { h, icon } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { toLocal } from "../../../../shared/js/utils/format.js";
import { operandsOf } from "../../model/formula.js";
import { sourceIn } from "../../model/manifest.js";
import { firstPair, pairsOf, sourcesOf } from "../../model/places.js";
import { kindOf, TAKES } from "../../model/types.js";
import { conditionList } from "./conditions.js";

const PATTERN = /^([A-Za-z0-9./_-]*?)(?:\{year\}(\{month\})?([./_-]?))?\{number:([1-9])(:year)?\}$/;
const CYCLES = [
  { value: "year", title: "Từ 1 mỗi năm" },
  { value: "plain", title: "Từ 1 mỗi năm, mã không ghi năm" },
  { value: "month", title: "Từ 1 mỗi tháng" },
  { value: "never", title: "Đánh số liên tục" },
];
const DIGITS = [2, 3, 4, 5, 6].map((count) => ({ value: String(count), title: `${count} chữ số` }));
const NO_SOURCE = "Ứng dụng chưa có bảng nào khác. Hãy thêm bảng cần tính trước.";
const MOST_PAIRS = 3;

function example(pattern) {
  const [year, month] = toLocal(Date.now()).split("-");
  return pattern.replace("{year}", year).replace("{month}", month).replace(/\{number:(\d)(?::year)?\}/, (_, digits) => "1".padStart(Number(digits), "0"));
}

const ON_ADDING = { value: "", title: "Khi thêm dòng" };

function stageInput({ id, field, entity, put, problem }) {
  if (!entity.workflow && !field.at) {
    return null;
  }
  const states = (entity.workflow?.states ?? []).slice(1).filter((state) => state.title);
  return labeled(id("cap-ma"), "Cấp mã", selectInput(id("cap-ma"), field.at ?? "", [ON_ADDING, ...states.map((state) => ({ value: state.name, title: `Khi tới ${state.title}` }))], (value) => put("at", value)), { problem: problem("at") });
}

export function codeInputs({ id, field, entity, put, refresh, problem }) {
  const found = PATTERN.exec(field.pattern ?? "");
  const wrong = problem("pattern") ?? problem();
  if (!found) {
    return labeled(id("mau"), "Mẫu mã", textInput(id("mau"), field.pattern, (typed) => put("pattern", typed.trim()), { onblur: refresh }), { problem: wrong, needed: true, hint: "Ví dụ: DN-{year}-{number:4}" });
  }
  const [, head, month, mark = "", digits, plain] = found;
  const cycle = month ? "month" : plain ? "plain" : field.pattern.includes("{year}") ? "year" : "never";
  const make = ({ first = head, turn = cycle, size = digits }) => {
    const middle = { year: `{year}${mark || "-"}`, month: `{year}{month}${mark || "-"}` }[turn] ?? "";
    put("pattern", `${first}${middle}{number:${size}${turn === "plain" ? ":year" : ""}}`);
  };
  return [
    labeled(id("dau-ma"), "Phần đầu của mã", textInput(id("dau-ma"), head, (typed) => make({ first: typed.replace(/[^A-Za-z0-9./_-]/g, "") }), { maxlength: "20", onblur: refresh }), {
      problem: wrong,
      hint: `Mã đầu tiên là ${example(field.pattern)}.`,
    }),
    labeled(id("chu-ky"), "Số thứ tự", selectInput(id("chu-ky"), cycle, CYCLES, (turn) => make({ turn }))),
    stageInput({ id, field, entity, put, problem }),
    labeled(id("chu-so"), "Độ dài số thứ tự", selectInput(id("chu-so"), digits, [...DIGITS, ...(DIGITS.some(({ value }) => value === digits) ? [] : [{ value: digits, title: `${digits} chữ số` }])], (size) => make({ size }))),
  ];
}

export function rollupInputs({ id, editor, entity, field, change, refresh, problem, under }) {
  const sources = sourcesOf(editor.manifest, entity, editor.kinds);
  const { rollup } = field;
  const at = sources.findIndex((item) => item.table === rollup.table && item.link === rollup.link && Boolean(item.matched) === Boolean(rollup.match));
  if (sources.length === 0) {
    return h("p", { class: "field-problem field-wide" }, NO_SOURCE);
  }
  const source = sources[at]?.source;
  const set = (values) => change((item) => (item.rollup = { ...item.rollup, ...values }));
  const pickSource = (index) => change((item) => (item.rollup = sourceIn(entity, sources[Number(index)], editor.kinds)));

  function pairRow(pair, place) {
    const box = id(`ghep-${place}`);
    const usable = pairsOf(entity, source, editor.kinds);
    const matches = usable.find((item) => item.field.name === pair.field)?.matches ?? [];
    const named = (list) => list.map((item) => ({ value: item.name, title: item.title }));
    const edit = (values) => change((item) => Object.assign(item.rollup.match[place], values));
    const pick = (name) => edit({ field: name, to: usable.find((item) => item.field.name === name).matches[0].name });
    return h(
      "li",
      { class: "condition", "data-key": box },
      h(
        "div",
        { class: "condition-parts" },
        selectInput(`${box}-day`, pair.field, named(usable.map((item) => item.field)), pick, { "aria-label": "Trường của bảng này" }),
        h("span", { class: "muted" }, "giống"),
        selectInput(`${box}-kia`, pair.to, named(matches), (name) => edit({ to: name }), { "aria-label": `Trường của bảng ${source.title}` }),
      ),
      h("button", { type: "button", class: "icon-button small", "aria-label": `Bỏ cặp ${place + 1}`, disabled: rollup.match.length === 1, onclick: () => change((item) => item.rollup.match.splice(place, 1)) }, icon("close")),
    );
  }

  function pairs() {
    const next = firstPair(entity, source, editor.kinds, rollup.match);
    return h(
      "div",
      { class: "field field-wide", "data-key": id("ghep") },
      h("span", { class: "field-label" }, `Tính các dòng của bảng ${source.title} có`),
      h("ol", { class: "conditions" }, rollup.match.map(pairRow)),
      button("Thêm cặp giống nhau", () => change((item) => item.rollup.match.push(next)), { kind: "secondary", symbol: "plus", disabled: rollup.match.length >= MOST_PAIRS || !next }),
    );
  }
  const measured = source?.fields.filter((item) => item.title && ["number", ...(["min", "max"].includes(rollup.take) ? ["date", "datetime", "time"] : [])].includes(kindOf(source, item, editor.kinds))) ?? [];
  const pickTake = (take) =>
    change((item) => {
      const { field: old, ...rest } = item.rollup;
      item.rollup = take === "count" ? { ...rest, take } : { ...rest, take, field: old ?? measured[0]?.name ?? "" };
    });
  const tables = [...(at < 0 ? [{ value: "", title: "Chọn bảng" }] : []), ...sources.map((item, index) => ({ value: String(index), title: item.title || "Bảng chưa đặt tên" }))];
  const fields = [...(measured.some((item) => item.name === rollup.field) ? [] : [{ value: "", title: "Chọn trường" }]), ...measured.map((item) => ({ value: item.name, title: item.title }))];
  return [
    labeled(id("nguon"), "Tính trên bảng", selectInput(id("nguon"), at < 0 ? "" : String(at), tables, pickSource), { needed: true, problem: problem("rollup") ?? problem("rollup", "table") }),
    labeled(id("cach"), "Cách tính", selectInput(id("cach"), rollup.take, TAKES, pickTake)),
    source && rollup.match ? pairs() : null,
    rollup.take === "count" ? null : labeled(id("truong-tinh"), "Trường được tính", selectInput(id("truong-tinh"), rollup.field, fields, (name) => set({ field: name })), { needed: true, problem: problem("rollup", "field") }),
    source
      ? h(
          "div",
          { class: "field field-wide", "data-key": id("chi-tinh") },
          h("span", { class: "field-label" }, "Chỉ tính các dòng"),
          (rollup.where ?? []).length === 0 ? h("p", { class: "field-hint condition-none" }, "Đang tính mọi dòng.") : null,
          conditionList({
            id: id("chi-tinh"),
            conditions: rollup.where ?? [],
            operands: operandsOf(editor.manifest, source, { links: false }),
            kinds: editor.kinds,
            moving: false,
            change: (edit, key) =>
              change((item) => {
                item.rollup.where ??= [];
                edit(item.rollup.where);
                if (item.rollup.where.length === 0) {
                  delete item.rollup.where;
                }
              }, key),
            problemOf: (place) => under("rollup", "where", place),
            refresh,
          }),
        )
      : null,
  ];
}
