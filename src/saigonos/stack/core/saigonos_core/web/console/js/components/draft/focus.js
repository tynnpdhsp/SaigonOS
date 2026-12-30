// SPDX-License-Identifier: Apache-2.0
export const focusOn = (id) => requestAnimationFrame(() => document.getElementById(id)?.focus());
