// SPDX-License-Identifier: Apache-2.0
import * as remote from "./remote.js";

export const PAGE_SIZE = 20;
let source = remote;

export function readFrom(other) {
  source = other;
}

export function listRows(model, entity, { words = [], filters = [], sort = [], page = 1, size = PAGE_SIZE, waiting = false, watched = false }, signal) {
  return source.listRows(model, entity, { words, filters, sort, page, size, waiting, watched }, signal);
}

// Mỗi dòng kết quả gồm giá trị của các nhóm rồi tới các số liệu
export const figures = (entity, { words = [], filters = [], by = [], take = [{ take: "count" }] }, signal) => source.figures(entity, { words, filters, by, take }, signal);

export const rowOf = (model, entity, id, signal) => source.rowOf(model, entity, id, signal);
export const linesOf = (model, entity, id, signal) => source.linesOf(model, entity, id, signal);
export const options = (entity, typed, columns, signal) => source.options(entity, typed, columns, signal);
export const people = (entity, field, typed, signal, most = 20) => source.people(entity, field, typed, signal, most);
export const historyOf = (entity, id, signal) => source.historyOf(entity, id, signal);
export const turnsOf = (entity, id, signal) => source.turnsOf(entity, id, signal);
export const stepsOf = (entity, id, signal) => source.stepsOf(entity, id, signal);
export const act = (entity, row, action, answer) => source.act(entity, row, action, answer);
export const pass = (entity, row, person, note) => source.pass(entity, row, person, note);
export const colleagues = (typed, signal) => source.colleagues(typed, signal);
export const commentsOf = (entity, id, signal) => source.commentsOf(entity, id, signal);
export const addComment = (entity, id, comment) => source.addComment(entity, id, comment);
export const dropComment = (entity, comment) => source.dropComment(entity, comment);
export const delegationsOf = (signal) => source.delegationsOf(signal);
export const addDelegation = (wanted) => source.addDelegation(wanted);
export const endDelegation = (id) => source.endDelegation(id);
export const noticesOf = (limit) => source.noticesOf(limit);
export const readNotice = (notice) => source.readNotice(notice);
export const readAll = () => source.readAll();
export const uploadFile = (file) => source.uploadFile(file);
export const fileUrl = (file) => source.fileUrl(file);
export const sendRows = (entity, key, items) => source.importRows(entity, key, items);
export const createRow = (entity, values, lines) => source.createRow(entity, values, lines);
export const updateRow = (entity, row, values, lines) => source.updateRow(entity, row, values, lines);
export const patchRow = (entity, row, values) => source.patchRow(entity, row, values);
export const deleteRow = (entity, row) => source.deleteRow(entity, row);
export const deletedRows = (entity, page, signal) => source.deletedRows(entity, page, PAGE_SIZE, signal);
export const restoreRow = (entity, row) => source.restoreRow(entity, row);
export const screensOf = () => source.screensOf();
export const keepScreen = (place, settings) => source.keepScreen(place, settings);
