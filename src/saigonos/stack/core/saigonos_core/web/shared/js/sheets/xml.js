// SPDX-License-Identifier: Apache-2.0
const TOKEN = /<!--[\s\S]*?-->|<\?[\s\S]*?\?>|<!\[CDATA\[([\s\S]*?)\]\]>|<(\/?)([^\s/>]+)((?:\s+[^\s=>]+\s*=\s*(?:"[^"]*"|'[^']*'))*)\s*(\/?)>|([^<]+)/g;
const ATTRIBUTE = /([^\s=]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g;
const NAMED = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" };

const plainName = (name) => name.slice(name.indexOf(":") + 1);

export function decoded(text) {
  return text.replace(/&(?:#x([0-9a-f]+)|#(\d+)|(\w+));/gi, (whole, hex, number, name) => {
    const code = hex ? Number.parseInt(hex, 16) : Number(number);
    return name ? (NAMED[name] ?? whole) : String.fromCodePoint(code);
  });
}

export const encoded = (text) =>
  text.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "").replace(/[&<>"]/g, (mark) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[mark]);

export function* tokens(text) {
  for (const [, data, closing, name, attributes, single, words] of text.matchAll(TOKEN)) {
    if (name) {
      const found = {};
      for (const [, key, first, second] of attributes.matchAll(ATTRIBUTE)) {
        found[plainName(key)] = decoded(first ?? second);
      }
      if (!closing) {
        yield { open: plainName(name), attributes: found };
      }
      if (closing || single) {
        yield { close: plainName(name) };
      }
    } else if (data !== undefined || words !== undefined) {
      yield { text: data ?? decoded(words) };
    }
  }
}
