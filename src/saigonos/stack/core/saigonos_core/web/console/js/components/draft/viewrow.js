// SPDX-License-Identifier: Apache-2.0
import { h } from "../../../../shared/js/components/dom.js";
import { labeled, selectInput, textInput, tick } from "../../../../shared/js/components/labeled.js";
import { button } from "../../../../shared/js/components/link.js";
import { moved } from "../../model/manifest.js";
import {
  boardable,
  COLUMN_LIMIT,
  columnOf,
  columnsOf,
  dated,
  dropView,
  firstColumns,
  groupable,
  kindTitle,
  nameable,
  numeric,
  pictured,
  rekindView,
  retitleView,
  setSide,
  setTake,
  SORT_LIMIT,
  sortable,
  tidyView,
  VIEW_KINDS,
  viewSentence,
} from "../../model/screens.js";
import { TAKES } from "../../model/types.js";
import { said } from "../../model/problems.js";
import { conditionList } from "./conditions.js";
import { check, chosenList, named, openedRow, rolesInput, sideInput, small } from "./pieces.js";

const ROW_NAME = { value: "", title: "Tên của dòng" };
const NOTHING = { value: "", title: "Không dùng" };
const MADE_AT = { value: "", title: "Lúc tạo" };
const LISTED = new Set(["list", "board"]);
const WAYS = [
  { value: "up", title: "Từ nhỏ tới lớn" },
  { value: "down", title: "Từ lớn tới nhỏ" },
];

export const screenOperands = (entity) => columnsOf(entity).map((field) => ({ name: field.name, title: field.title, field, entity }));

export function sortRows({ id, sort = [], fields, change, problem }) {
  const used = sort.map((item) => item.field);
  const left = fields.filter((field) => !used.includes(field.name));
  return h(
    "div",
    { class: "field field-wide", "data-key": id },
    h("span", { class: "field-label" }, "Sắp xếp"),
    sort.length === 0 ? h("p", { class: "field-hint condition-none" }, "Dòng mới nhất ở trên.") : null,
    h(
      "ol",
      { class: "doers sorts" },
      sort.map((item, place) =>
        h(
          "li",
          { "data-key": `${id}-${place}` },
          selectInput(`${id}-${place}`, item.field, named(fields.filter((field) => field.name === item.field || left.includes(field))), (name) => change((list) => (list[place].field = name)), { "aria-label": `Sắp xếp theo, thứ ${place + 1}` }),
          selectInput(`${id}-${place}-chieu`, item.down ? "down" : "up", WAYS, (way) => change((list) => (list[place] = { field: list[place].field, ...(way === "down" ? { down: true } : {}) })), { "aria-label": "Chiều sắp xếp" }),
          small("close", "Bỏ cách sắp xếp này", () => change((list) => list.splice(place, 1))),
        ),
      ),
    ),
    problem ? h("p", { class: "field-problem" }, problem) : null,
    sort.length < SORT_LIMIT && left.length > 0 ? button(sort.length > 0 ? "Xếp tiếp theo trường khác" : "Chọn cách sắp xếp", () => change((list) => list.push({ field: left[0].name })), { kind: "secondary", symbol: "plus" }) : null,
  );
}

export function whereInput({ id, title, none, where = [], entity, kinds, change, under, refresh }) {
  return h(
    "div",
    { class: "field field-wide", "data-key": id },
    h("span", { class: "field-label" }, title),
    where.length > 0 ? null : h("p", { class: "field-hint condition-none" }, none),
    conditionList({ id, conditions: where, operands: screenOperands(entity), kinds, change, problemOf: (place) => under("where", place), refresh, spans: true }),
  );
}

export function measureInputs({ id, item, entity, kinds, change, problem, under }) {
  const numbers = numeric(entity, kinds);
  const offered = TAKES.filter(({ value }) => value === "count" || numbers.length > 0);
  return [
    labeled(id("cach"), "Cách tính", selectInput(id("cach"), item.take ?? "count", offered, (take) => change((target) => setTake(target, take, entity, kinds)))),
    item.take ? labeled(id("tinh"), "Trường được tính", selectInput(id("tinh"), item.field ?? "", [...(numbers.some((field) => field.name === item.field) ? [] : [{ value: item.field ?? "", title: "Chọn trường" }]), ...named(numbers)], (name) => change((target) => (target.field = name))), { problem: under("field") ?? problem() }) : null,
  ];
}

export function viewRow({ editor, at, index, opened, toggle, refresh, visit }) {
  const entity = editor.manifest.entities[at];
  const view = entity.views[index];
  const kind = view.kind ?? "list";
  const { kinds } = editor;
  const published = editor.published.entity(entity.name);
  const id = (...parts) => ["man-hinh", index, ...parts].join("-");
  const places = ["entities", at, "views", index];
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
      edit(target.views[index], target, manifest);
      tidyView(target.views[index]);
    }, key && `${at}-${id(key)}`);
  const list = (key, start = []) => (edit) =>
    change((target) => {
      target[key] = [...(target[key] ?? start)];
      edit(target[key]);
    });
  const side = (key) => ({ field, each }) =>
    change((target, owner) => {
      setSide(target, key, field, owner, kinds);
      if (each) {
        target[key].each = each;
      }
    });
  const choose = (key, title, fields, none, more = {}) => {
    const known = fields.some((field) => field.name === view[key]);
    return labeled(id(key), title, selectInput(id(key), view[key] ?? "", [...(none ? [none] : known ? [] : [{ value: view[key] ?? "", title: "Chọn trường" }]), ...named(fields)], (name) => change((target) => (target[key] = name))), { problem: under(key), ...more });
  };

  function kindInputs() {
    const days = dated(entity, kinds);
    const groups = groupable(entity, kinds);
    switch (kind) {
      case "board":
        return [sideInput({ id: id("by"), title: "Mỗi cột là một", side: view.by, fields: boardable(entity), entity, kinds, put: side("by"), problem: under("by") }), choose("label", "Tên trên thẻ", nameable(entity), ROW_NAME)];
      case "calendar":
        return [
          choose("date", "Xếp vào ngày", days),
          choose("until", "Kéo dài tới ngày", days.filter((field) => field.name !== view.date), NOTHING),
          sideInput({ id: id("by"), title: "Màu theo", side: view.by, fields: boardable(entity), entity, kinds, none: "Một màu", put: side("by"), problem: under("by") }),
          choose("label", "Chữ hiện trên lịch", nameable(entity), ROW_NAME),
        ];
      case "gallery":
        return [choose("image", "Ảnh lấy từ", pictured(entity)), choose("label", "Tên dưới ảnh", nameable(entity), ROW_NAME)];
      case "report":
        return [
          sideInput({ id: id("by"), title: "Mỗi dòng của báo cáo là một", side: view.by, fields: groups, entity, kinds, put: side("by"), problem: under("by") }),
          sideInput({ id: id("split"), title: "Mỗi cột của báo cáo là một", side: view.split, fields: groups, entity, kinds, none: "Không chia cột", put: side("split"), problem: under("split") }),
          measureInputs({ id, item: view, entity, kinds, change, problem, under }),
          choose("date", "Lọc thời gian theo", days.filter((field) => field.name !== "created_at"), MADE_AT),
        ];
      default:
        return [sideInput({ id: id("by"), title: "Gom nhóm theo", side: view.by, fields: groups, entity, kinds, none: "Không gom nhóm", put: side("by"), problem: under("by") })];
    }
  }

  function columnsInput() {
    const label = entity.label ?? entity.fields.find((field) => field.title)?.name;
    const first = LISTED.has(kind) ? firstColumns(entity).filter((name) => name !== view.by?.field || kind !== "board") : [];
    const text = { list: "Tên của dòng luôn ở cột đầu tiên.", board: "Các trường hiện dưới tên của mỗi thẻ.", calendar: "Hiện ở lịch theo tuần, dưới tên của dòng.", gallery: "Hiện dưới mỗi ảnh." }[kind];
    return chosenList({
      id: id("cot"),
      title: kind === "list" ? "Các cột" : "Các trường hiện kèm",
      names: view.columns ?? first,
      options: named(columnsOf(entity).filter((field) => field.name !== label)),
      change: list("columns", first),
      add: kind === "list" ? "Thêm cột" : "Thêm trường",
      most: COLUMN_LIMIT,
      hint: text,
      problem: under("columns"),
    });
  }

  function listTicks() {
    const numbers = numeric(entity, kinds);
    const totals = view.totals ?? [];
    return [
      numbers.length > 0
        ? h(
            "div",
            { class: "field field-wide", "data-key": id("tong") },
            h("span", { class: "field-label" }, "Dòng tổng ở cuối bảng"),
            h("div", { class: "choices tight" }, numbers.map((field) => check(id("tong", field.name), field.title, totals.includes(field.name), (checked) => change((target) => (target.totals = checked ? [...totals, field.name] : totals.filter((name) => name !== field.name)))))),
          )
        : null,
      h("div", { class: "field field-wide" }, tick(id("sua"), "Cho sửa ngay trong bảng", view.edit, (checked) => change((target) => (target.edit = checked)), "Người có quyền sửa bấm nút Sửa trong bảng rồi gõ thẳng vào ô.")),
    ];
  }

  function details() {
    const others = VIEW_KINDS.filter((option) => option.kind === kind || option.fits(entity)).map((option) => ({ value: option.kind, title: option.title }));
    return h(
      "div",
      { class: "field-editor" },
      h(
        "div",
        { class: "fields" },
        labeled(id("ten"), "Tên màn hình", textInput(id("ten"), view.title, (typed) => change((target, owner, manifest) => retitleView(manifest, owner, published, target, typed), "ten"), { maxlength: "100", placeholder: "Ví dụ: Đơn chờ duyệt", onblur: refresh }), { needed: true, problem: problem("title") ?? problem("name") }),
        labeled(id("kieu"), "Kiểu màn hình", selectInput(id("kieu"), kind, others, (value) => change((target, owner) => rekindView(owner, target, value, kinds)))),
        kindInputs(),
        kind === "report" ? null : columnsInput(),
        whereInput({ id: id("loc"), title: "Chỉ hiện các dòng", none: "Mọi dòng mà người xem có quyền.", where: view.where, entity, kinds, change: (edit, key) => change((target) => edit((target.where ??= [])), key), under, refresh }),
        kind === "report" || kind === "calendar" ? null : sortRows({ id: id("xep"), sort: view.sort, fields: sortable(entity), change: list("sort"), problem: under("sort") }),
        kind === "list" ? listTicks() : null,
        rolesInput({ id: id("vai-tro"), title: "Vai trò thấy màn hình này", hint: "Không chọn vai trò nào thì ai xem được bảng đều thấy. Quyền xem dữ liệu vẫn theo mục Vai trò và quyền.", manifest: editor.manifest, roles: view.roles, change: (roles) => change((target) => (target.roles = roles)) }),
      ),
      problem() && !view.take ? h("p", { class: "field-problem" }, problem()) : null,
      h(
        "div",
        { class: "actions" },
        button("Xem thử màn hình", () => visit({ table: entity.name, path: `du-lieu/${entity.name}?man=${view.name}`, roles: view.roles }), { kind: "secondary" }),
        button("Lên trên", () => {
          editor.openedStep = { part: "views", index: index - 1 };
          editor.change((manifest) => moved(manifest.entities[at].views, index, index - 1));
        }, { kind: "secondary", symbol: "up", disabled: index === 0 }),
        button("Xóa màn hình", () => {
          editor.openedStep = null;
          editor.change((manifest) => dropView(manifest, manifest.entities[at], manifest.entities[at].views[index]));
        }, { kind: "danger-line", symbol: "trash" }),
      ),
    );
  }

  const broken = [view.by?.field, view.date, view.image].some((name) => name && !columnOf(entity, name));
  return openedRow({
    key: `views-${index}`,
    opened,
    title: view.title || "Màn hình chưa có tên",
    sentence: broken ? `${kindTitle(kind)}: có trường đã bỏ khỏi bảng.` : viewSentence(entity, view),
    tags: view.roles?.length ? [`${view.roles.length} vai trò`] : [],
    wrong: Boolean(under()),
    toggle,
    details,
  });
}
