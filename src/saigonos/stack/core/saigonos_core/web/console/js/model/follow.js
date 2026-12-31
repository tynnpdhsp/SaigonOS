// SPDX-License-Identifier: Apache-2.0
import { mapPlaces } from "./words.js";

const LISTS = ["columns", "totals"];
const FORM_PARTS = ["fields", "results"];
const NAMES = ["label", "field", "date", "until", "image"];
const TEXTS = ["text", "sub", "over", "agency", "number", "place"];
const SIGNED = ["title", "note", "name"];
const FLOWING = new Set(["state", "state_at", "due_at"]);
const FLOW_PAGES = new Set(["waiting", "watch"]);

const find = (manifest, name) => manifest.entities.find((entity) => entity.name === name);
const headOf = (path) => path.split(".")[0];

export function mapConditions(conditions, entity, change) {
  for (const condition of conditions ?? []) {
    for (const side of ["field", "other"].filter((key) => condition[key])) {
      condition[side] = change(entity, condition[side]);
    }
  }
}

function mapView(view, entity, change) {
  for (const key of LISTS) {
    view[key] &&= view[key].map((name) => change(entity, name));
  }
  for (const key of NAMES.filter((name) => view[name])) {
    view[key] = change(entity, view[key]);
  }
  for (const side of [view.by, view.split, ...(view.sort ?? [])].filter(Boolean)) {
    side.field = change(entity, side.field);
  }
  mapConditions(view.where, entity, change);
}

function mapTexts(block, edit) {
  for (const key of TEXTS.filter((name) => block[name])) {
    block[key] = edit(block[key]);
  }
  block.receivers &&= block.receivers.map(edit);
  for (const sign of block.signs ?? []) {
    for (const key of SIGNED.filter((name) => sign[name])) {
      sign[key] = edit(sign[key]);
    }
  }
}

// Màn hình, mẫu in và trang chủ dùng tên cột, nên đi theo khi tên cột đổi
export function mapScreens(manifest, change) {
  for (const entity of manifest.entities) {
    for (const part of FORM_PARTS.filter((key) => entity.public?.[key])) {
      entity.public[part] = entity.public[part].map((name) => change(entity, name));
    }
    (entity.views ?? []).forEach((view) => mapView(view, entity, change));
    for (const print of entity.prints ?? []) {
      mapConditions(print.when, entity, change);
      for (const block of print.blocks) {
        const lines = block.table && find(manifest, block.table);
        if (lines) {
          block.columns &&= block.columns.map((name) => change(lines, name));
        }
        if (block.date) {
          block.date = change(entity, block.date);
        }
        mapTexts(block, (text) => mapPlaces(text, (path) => change(entity, path)));
      }
    }
  }
  for (const block of manifest.home ?? []) {
    const entity = find(manifest, block.table);
    if (entity) {
      mapView(block, entity, change);
    }
  }
}

export function renameTable(manifest, old, fresh) {
  const blocks = manifest.entities.flatMap((entity) => entity.prints ?? []).flatMap((print) => print.blocks);
  for (const item of [...blocks, ...(manifest.home ?? []), ...(manifest.menu ?? [])].filter(({ table }) => table === old)) {
    item.table = fresh;
  }
}

export function renameView(manifest, entity, old, fresh) {
  for (const item of [...(manifest.home ?? []), ...(manifest.menu ?? [])].filter(({ table, view }) => table === entity.name && view === old)) {
    item.view = fresh;
  }
}

export const screenConditions = (manifest) => [
  ...manifest.entities.flatMap((entity) => [...(entity.views ?? []).map((view) => ({ entity, conditions: view.where })), ...(entity.prints ?? []).map((print) => ({ entity, conditions: print.when }))]),
  ...(manifest.home ?? []).map((block) => ({ entity: find(manifest, block.table), conditions: block.where })),
];

export function mapRoles(manifest, old, fresh) {
  for (const item of [...manifest.entities.flatMap((entity) => entity.views ?? []), ...(manifest.home ?? [])].filter(({ roles }) => roles)) {
    item.roles = item.roles.flatMap((role) => (role === old ? (fresh ?? []) : role));
    tidyScreen(item);
  }
}

const EMPTY = new Set(["columns", "where", "sort", "totals", "roles", "when", "receivers"]);

export function tidyScreen(item) {
  for (const [key, value] of Object.entries(item)) {
    if (value === undefined || value === null || value === false || value === "" || (EMPTY.has(key) && value.length === 0)) {
      if (key !== "title" && !(key === "text" && item.kind === "text")) {
        delete item[key];
      }
    }
  }
  if (item.take === "count") {
    delete item.take;
  }
  if (!item.take) {
    delete item.field;
  }
}

function without(item, gone, needed) {
  for (const key of LISTS) {
    item[key] &&= item[key].filter((name) => !gone(name));
  }
  item.where &&= item.where.filter((condition) => !gone(condition.field));
  item.sort &&= item.sort.filter((sort) => !gone(sort.field));
  if (item.field && gone(item.field)) {
    delete item.field;
    delete item.take;
  }
  for (const key of ["label", "until", "date"].filter((name) => item[name] && gone(item[name]) && !needed.includes(name))) {
    delete item[key];
  }
  for (const key of ["by", "split"].filter((name) => item[name] && gone(item[name].field) && !needed.includes(name))) {
    delete item[key];
  }
  tidyScreen(item);
}

const NEEDED = { board: ["by"], calendar: ["date"], report: ["by"], chart: ["by"] };

// Bỏ trường thì các chỗ không bắt buộc bỏ theo, chỗ bắt buộc để lại cho người soạn chọn trường khác
function forgetNames(manifest, entity, gone) {
  for (const part of FORM_PARTS.filter((key) => entity.public?.[key])) {
    entity.public[part] = entity.public[part].filter((name) => !gone(name));
  }
  (entity.views ?? []).forEach((view) => without(view, gone, NEEDED[view.kind] ?? []));
  for (const print of entity.prints ?? []) {
    print.when &&= print.when.filter((condition) => !gone(condition.field));
    print.blocks.filter((block) => block.date && gone(block.date)).forEach((block) => delete block.date);
    tidyScreen(print);
  }
  const blocks = manifest.entities.flatMap((other) => other.prints ?? []).flatMap((print) => print.blocks);
  blocks.filter((block) => block.table === entity.name).forEach((block) => without(block, gone, []));
  (manifest.home ?? []).filter((block) => block.table === entity.name).forEach((block) => without(block, gone, NEEDED[block.kind] ?? []));
}

export const forgetColumn = (manifest, entity, name) => forgetNames(manifest, entity, (path) => headOf(path) === name);

export function forgetFlow(manifest, entity) {
  for (const view of (entity.views ?? []).filter((item) => item.kind === "board" && item.by.field === "state")) {
    entity.views = entity.views.filter((item) => item !== view);
  }
  forgetNames(manifest, entity, (path) => FLOWING.has(headOf(path)));
  for (const print of entity.prints ?? []) {
    print.blocks = print.blocks.filter((block) => block.kind !== "steps");
  }
  tidyPages(manifest);
}

const withoutValue = (conditions, name, gone) =>
  conditions.flatMap((condition) => {
    if (condition.field !== name || ![condition.value].flat().includes(gone)) {
      return [condition];
    }
    const left = [condition.value].flat().filter((value) => value !== gone);
    return left.length > 0 ? [{ ...condition, value: left.length > 1 ? left : left[0] }] : [];
  });

// Bỏ một trạng thái khỏi bộ lọc của màn hình, mẫu in và trang chủ
export function forgetValue(manifest, entity, name, gone) {
  for (const item of [...(entity.views ?? []), ...(manifest.home ?? []).filter((block) => block.table === entity.name)]) {
    item.where &&= withoutValue(item.where, name, gone);
    tidyScreen(item);
  }
  for (const print of entity.prints ?? []) {
    print.when &&= withoutValue(print.when, name, gone);
    tidyScreen(print);
  }
}

export const isFlowing = (manifest) => manifest.entities.some((entity) => entity.workflow);

// Trang chủ và menu chỉ giữ các mục còn mở được
export function tidyPages(manifest) {
  const views = new Set(manifest.entities.flatMap((entity) => (entity.views ?? []).map((view) => `${entity.name}.${view.name}`)));
  const opens = ({ table }) => find(manifest, table) && !find(manifest, table).part_of;
  if (manifest.home) {
    manifest.home = manifest.home.filter((block) => !block.table || find(manifest, block.table));
    manifest.home.filter((block) => block.view && !views.has(`${block.table}.${block.view}`)).forEach((block) => delete block.view);
    if (manifest.home.length === 0) {
      delete manifest.home;
    }
  }
  if (manifest.menu) {
    manifest.menu = manifest.menu.filter((item) => (item.show ? (item.show === "home" ? manifest.home : !FLOW_PAGES.has(item.show) || isFlowing(manifest)) : opens(item) && (!item.view || views.has(`${item.table}.${item.view}`))));
    if (manifest.menu.length === 0) {
      delete manifest.menu;
    }
  }
  for (const entity of manifest.entities) {
    if (entity.views?.length === 0) {
      delete entity.views;
    }
    for (const print of entity.prints ?? []) {
      print.blocks = print.blocks.filter((block) => !block.table || find(manifest, block.table)?.part_of === entity.name);
    }
    tidyTabs(manifest, entity);
  }
}

export function partsFor(manifest, entity) {
  const linked = manifest.entities.some((other) => other.fields.some((field) => field.entity === entity.name));
  return [
    "fields",
    ...(manifest.entities.some((other) => other.part_of === entity.name) ? ["lines"] : []),
    ...(linked ? ["links"] : []),
    ...(entity.comments ? ["comments"] : []),
    ...(entity.workflow ? ["steps"] : []),
    "history",
  ];
}

export function tidyTabs(manifest, entity) {
  if (!entity.tabs) {
    return;
  }
  const known = partsFor(manifest, entity);
  entity.tabs.forEach((tab) => (tab.parts = tab.parts.filter((part) => known.includes(part))));
  entity.tabs = entity.tabs.filter((tab) => tab.parts.length > 0);
  if (entity.tabs.length === 0) {
    delete entity.tabs;
  }
}
