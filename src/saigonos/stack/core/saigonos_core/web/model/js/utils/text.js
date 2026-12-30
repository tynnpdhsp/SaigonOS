// SPDX-License-Identifier: Apache-2.0
import { plain } from "../../../shared/js/utils/names.js";

export function pattern(word) {
  return `*${plain(word).replace(/[\\%_]/g, "\\$&")}*`;
}
