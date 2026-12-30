// SPDX-License-Identifier: Apache-2.0
import { complete, Published } from "./manifest.js";

const PAUSE = 700;
const STEP = 1200;
const REMEMBERED = 60;

export class Editor {
  constructor(draft, save) {
    this.id = draft.id;
    this.revision = draft.revision;
    this.manifest = complete(draft.manifest);
    this.template = draft.template;
    this.problems = draft.problems;
    this.kinds = draft.kinds;
    this.savedAt = draft.updated_at;
    this.published = new Published(draft.published);
    this.save = save;
    this.state = "saved";
    this.failure = null;
    this.past = [];
    this.future = [];
    this.step = { key: null, at: 0 };
    this.timer = null;
    this.saving = null;
    this.listeners = new Set();
    this.selected = 0;
    this.opened = null;
    this.openedRule = null;
    this.openedStep = null;
    this.area = null;
    this.visit = null;
    this.tables = null;
  }

  listen(listener, signal) {
    this.listeners.add(listener);
    signal?.addEventListener("abort", () => this.listeners.delete(listener));
  }

  tell() {
    this.listeners.forEach((listener) => listener());
  }

  change(edit, key = null) {
    const now = Date.now();
    const joined = key !== null && key === this.step.key && now - this.step.at < STEP;
    if (!joined) {
      this.past = [...this.past, this.manifest].slice(-REMEMBERED);
    }
    this.step = { key, at: now };
    this.future = [];
    const fresh = structuredClone(this.manifest);
    const result = edit(fresh);
    this.use(fresh);
    return result;
  }

  use(manifest) {
    this.manifest = manifest;
    this.selected = Math.max(0, Math.min(this.selected, manifest.entities.length - 1));
    if (this.state !== "conflict") {
      this.state = "waiting";
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.flush(), PAUSE);
    }
    this.tell();
  }

  travel(from, to) {
    if (from.length > 0) {
      to.push(this.manifest);
      this.step = { key: null, at: 0 };
      this.use(from.pop());
    }
  }

  undo() {
    this.travel(this.past, this.future);
  }

  redo() {
    this.travel(this.future, this.past);
  }

  async flush() {
    clearTimeout(this.timer);
    while (this.state !== "saved" && this.state !== "conflict") {
      this.saving ??= this.send();
      await this.saving;
      if (this.state === "failed") {
        return false;
      }
    }
    return this.state === "saved";
  }

  async send() {
    const sent = this.manifest;
    this.state = "saving";
    this.tell();
    try {
      const saved = await this.save(this.id, { revision: this.revision, manifest: sent });
      this.revision = saved.revision;
      this.savedAt = saved.updated_at;
      this.failure = null;
      this.state = this.manifest === sent ? "saved" : "waiting";
      if (this.state === "saved") {
        this.problems = saved.problems;
        this.kinds = { ...this.kinds, ...saved.kinds };
      }
    } catch (error) {
      this.state = error.status === 409 || error.status === 404 ? "conflict" : "failed";
      this.failure = error.message;
    } finally {
      this.saving = null;
      this.tell();
    }
  }

  problemsUnder(...path) {
    return this.problems.filter((problem) => path.every((part, index) => problem.path[index] === part));
  }

  problemAt(...path) {
    return this.problems.find((problem) => problem.path.length === path.length && path.every((part, index) => problem.path[index] === part)) ?? null;
  }
}
