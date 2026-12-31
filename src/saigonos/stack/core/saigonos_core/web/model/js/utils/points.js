// SPDX-License-Identifier: Apache-2.0
// Ô của trường liên kết có trỏ tới dòng này không, kể cả khi trường chọn nhiều dòng
export const pointsAt = (cell, id) => (Array.isArray(cell) ? cell.includes(id) : cell === id);
