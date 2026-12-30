// SPDX-License-Identifier: Apache-2.0
import { HANDLERS } from "./dom.js";

const TICKED = new Set(["checkbox", "radio"]);

const keyOf = (node) => node.dataset?.key ?? (node.id || null);

function same(old, fresh) {
  return old.nodeType === fresh.nodeType && old.nodeName === fresh.nodeName && old.type === fresh.type && keyOf(old) === keyOf(fresh);
}

function patchAttributes(old, fresh) {
  for (const { name } of [...old.attributes]) {
    if (!fresh.hasAttribute(name)) {
      old.removeAttribute(name);
    }
  }
  for (const { name, value } of fresh.attributes) {
    if (old.getAttribute(name) === value) {
      continue;
    }
    if (name === "style") {
      old.style.cssText = value;
    } else {
      old.setAttribute(name, value);
    }
  }
}

function patchHandlers(old, fresh) {
  for (const key of old[HANDLERS] ?? []) {
    old[key] = null;
  }
  for (const key of fresh[HANDLERS] ?? []) {
    old[key] = fresh[key];
  }
  old[HANDLERS] = fresh[HANDLERS];
}

function patchChildren(old, fresh) {
  const keyed = new Map([...old.children].filter(keyOf).map((node) => [keyOf(node), node]));
  let at = old.firstChild;
  for (const next of [...fresh.childNodes]) {
    const key = keyOf(next);
    const found = key ? keyed.get(key) : at && !keyOf(at) && same(at, next) ? at : null;
    if (!found) {
      old.insertBefore(next, at);
      continue;
    }
    if (found === at) {
      at = at.nextSibling;
    } else {
      old.insertBefore(found, at);
    }
    morph(found, next);
  }
  while (at) {
    const gone = at;
    at = at.nextSibling;
    gone.remove();
  }
}

function patchValue(old, fresh) {
  if (TICKED.has(old.type)) {
    old.checked = fresh.checked;
  } else if ("value" in old && old.nodeName !== "LI" && old.nodeName !== "BUTTON" && old.value !== fresh.value) {
    old.value = fresh.value;
  }
}

export function morph(old, fresh) {
  if (!same(old, fresh)) {
    old.replaceWith(fresh);
    return fresh;
  }
  if (old.nodeType === Node.TEXT_NODE) {
    if (old.data !== fresh.data) {
      old.data = fresh.data;
    }
    return old;
  }
  if (old.dataset?.keep === undefined) {
    patchAttributes(old, fresh);
    patchHandlers(old, fresh);
    patchChildren(old, fresh);
    patchValue(old, fresh);
  }
  return old;
}

// Vẽ lại giữa lúc nhấn chuột làm nút bị xê dịch và mất lượt bấm, nên chờ tới khi thả chuột
const HELD = 600;
const waiting = new Set();
let pressed = false;
let timer = null;

function release() {
  clearTimeout(timer);
  pressed = false;
  const parts = [...waiting];
  waiting.clear();
  parts.forEach((refresh) => refresh());
}

function releaseAfter(pause) {
  clearTimeout(timer);
  timer = setTimeout(release, pause);
}

export function watchPresses(page) {
  page.addEventListener("pointerdown", () => ((pressed = true), releaseAfter(HELD)), true);
  ["pointerup", "pointercancel"].forEach((name) => page.addEventListener(name, () => releaseAfter(0), true));
  ["click", "input", "change"].forEach((name) => page.addEventListener(name, () => (pressed = false), true));
}

if (globalThis.window) {
  watchPresses(window);
}

export function live(draw) {
  let node = draw();
  let busy = false;
  let again = false;

  // Gỡ ô đang gõ thì trình duyệt gọi onblur ngay giữa lúc vẽ. Lần vẽ đó chờ lần này xong
  function refresh() {
    again = true;
    if (busy) {
      return;
    }
    if (pressed) {
      waiting.add(refresh);
      return;
    }
    busy = true;
    try {
      while (again) {
        again = false;
        node = morph(node, draw());
      }
    } finally {
      busy = false;
    }
  }

  return { node, refresh };
}
