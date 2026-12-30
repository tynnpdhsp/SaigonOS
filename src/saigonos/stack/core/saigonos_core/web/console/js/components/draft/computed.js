// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput } from "../../../../shared/js/components/labeled.js";
import { operandsOf } from "../../model/formula.js";
import { sourcesOf } from "../../model/places.js";
import { kindOf, TAKES } from "../../model/types.js";
import { conditionList } from "./conditions.js";

const PATTERN = /^([A-Za-z0-9./_-]*?)(?:\{year\}(\{month\})?([./_-]?))?\{number:([1-9])\}$/;
const CYCLES = [
  { value: "year", title: "Từ 1 mỗi năm" },
  { value: "month", title: "Từ 1 mỗi tháng" },
  { value: "never", title: "Đánh số liên tục" },
];
const DIGITS = [3, 4, 5, 6].map((count) => ({ value: String(count), title: `${count} chữ số` }));
const NO_SOURCE = "Chưa có bảng nào liên kết tới bảng này. Hãy thêm ở bảng kia một trường Liên kết bảng khác, hoặc đặt bảng kia làm bảng con.";

function example(pattern) {
  const [year, month] = new Date().toISOString().split("-");
  return pattern.replace("{year}", year).replace("{month}", month).replace(/\{number:(\d)\}/, (_, digits) => "1".padStart(Number(digits), "0"));
}

export function codeInputs({ id, field, put, refresh, problem }) {
  const found = PATTERN.exec(field.pattern ?? "");
  const wrong = problem("pattern") ?? problem();
  if (!found) {
    return labeled(id("mau"), "Mẫu mã", textInput(id("mau"), field.pattern, (typed) => put("pattern", typed.trim()), { onblur: refresh }), { problem: wrong, needed: true, hint: "Ví dụ: DN-{year}-{number:4}" });
  }
  const [, head, month, mark = "", digits] = found;
  const cycle = month ? "month" : field.pattern.includes("{year}") ? "year" : "never";
  const make = ({ first = head, turn = cycle, size = digits }) => {
    const middle = { year: `{year}${mark || "-"}`, month: `{year}{month}${mark || "-"}`, never: "" }[turn];
    put("pattern", `${first}${middle}{number:${size}}`);
  };
  return [
    labeled(id("dau-ma"), "Phần đầu của mã", textInput(id("dau-ma"), head, (typed) => make({ first: typed.replace(/[^A-Za-z0-9./_-]/g, "") }), { maxlength: "20", onblur: refresh }), {
      problem: wrong,
      hint: `Mã đầu tiên là ${example(field.pattern)}.`,
    }),
    labeled(id("chu-ky"), "Số thứ tự", selectInput(id("chu-ky"), cycle, CYCLES, (turn) => make({ turn }))),
    labeled(id("chu-so"), "Độ dài số thứ tự", selectInput(id("chu-so"), digits, [...DIGITS, ...(DIGITS.some(({ value }) => value === digits) ? [] : [{ value: digits, title: `${digits} chữ số` }])], (size) => make({ size }))),
  ];
}

export function rollupInputs({ id, editor, entity, field, change, refresh, problem, under }) {
  const sources = sourcesOf(editor.manifest, entity);
  const { rollup } = field;
  const at = sources.findIndex((item) => item.table === rollup.table && item.link === rollup.link);
  if (sources.length === 0) {
    return h("p", { class: "field-problem field-wide" }, NO_SOURCE);
  }
  const source = sources[at]?.source;
  const set = (values) => change((item) => (item.rollup = { ...item.rollup, ...values }));
  const pickSource = (index) => {
    const { table, link } = sources[Number(index)];
    change((item) => (item.rollup = { table, ...(link ? { link } : {}), take: "count" }));
  };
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
