// SPDX-License-Identifier: Apache-2.0
import * as remote from "./remote.js";

export const PAGE_SIZE = 20;
let source = remote;

export function readFrom(other) {
  source = other;
}

export function listRows(model, entity, { words = [], filters = [], sort = null, page = 1, size = PAGE_SIZE }, signal) {
  return source.listRows(model, entity, { words, filters, sort, page, size }, signal);
}

export const rowOf = (model, entity, id, signal) => source.rowOf(model, entity, id, signal);
export const linesOf = (model, entity, id, signal) => source.linesOf(model, entity, id, signal);
export const options = (entity, typed, columns, signal) => source.options(entity, typed, columns, signal);
export const people = (entity, field, typed, signal, most = 20) => source.people(entity, field, typed, signal, most);
export const historyOf = (entity, id, signal) => source.historyOf(entity, id, signal);
export const uploadFile = (file) => source.uploadFile(file);
export const fileUrl = (file) => source.fileUrl(file);
export const addRows = (entity, rows) => source.addRows(entity, rows);
export const createRow = (entity, values, lines) => source.createRow(entity, values, lines);
export const updateRow = (entity, row, values, lines) => source.updateRow(entity, row, values, lines);
export const deleteRow = (entity, row) => source.deleteRow(entity, row);
