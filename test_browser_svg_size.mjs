import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const scripts = Array.from(readFileSync("index.html", "utf8").matchAll(/<script>([\s\S]*?)<\/script>/g), m => m[1]);
function app(storage = new Map()) {
  const nodes = new Map();
  const downloads = new Map();
  class Element {
    constructor(tag) {
      this.tag = tag;
      this.children = [];
      this.handlers = {};
      this.style = {};
      this.dataset = {};
      this._value = "";
    }
    setAttribute(key, value) {
      this[key] = value;
      if (key === "id") nodes.set(value, this);
    }
    get options() { return this.children.filter(n => n.tag === "option"); }
    get value() { return this._value; }
    set value(v) {
      this._value = this.tag === "select" && !this.options.some(o => o.value === v) ? "" : v;
    }
    appendChild(node) {
      node.parent = this;
      this.children.push(node);
      if (node.tag === "option" && this.children.length === 1) this._value = node.value;
      return node;
    }
    append(...nodes) { nodes.forEach(n => this.appendChild(n)); }
    prepend(node) { this.children.unshift(node); }
    remove() {
      if (this.parent) this.parent.children = this.parent.children.filter(n => n !== this);
    }
    click() { if (this.tag === "a") downloads.set(this.download, blobs.get(this.href)); }
    addEventListener(event, handler) { this.handlers[event] = handler; }
    fire(event) { return this.handlers[event]?.(); }
  }

  const get = id => {
    if (!nodes.has(id)) nodes.set(id, new Element("div"));
    return nodes.get(id);
  };
  const blobs = new Map();
  const context = vm.createContext({
    document: {
      getElementById: get,
      createElement: tag => new Element(tag),
      querySelectorAll: () => [],
      body: new Element("body"),
    },
    localStorage: { getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value) },
    URL: { createObjectURL(blob) { const url = "blob:" + blobs.size; blobs.set(url, blob); return url; }, revokeObjectURL() {} },
    Blob, setTimeout() {},
  });
  for (const script of scripts) vm.runInContext(script, context);
  return { get, storage, downloads };
}

const key = mode => "virtualdesigner." + mode + ".v1";
function actions(ui, mode) {
  return ui.get(mode + "Form").children.find(n => n.class === "actions").children;
}
async function load(ui, mode, spec) {
  const input = actions(ui, mode).find(n => n.type === "file");
  input.files = [{ text: async () => JSON.stringify(spec) }];
  await input.fire("change");
}

for (const mode of ["avatar", "space", "item"]) {
  test(mode + ": custom SVG width survives JSON import, export, and reload", async () => {
    const ui = app();
    for (const size of [128, 768, 2048, 512]) {
      await load(ui, mode, { format: key(mode), name: "Test", size });
      const width = ui.get(mode + "-size");
      assert.equal(width.value, String(size));
      assert.ok(width.options.length <= 4);
      const height = mode === "space" ? Math.round(size * 0.75) : size;
      assert.match(ui.get(mode + "Preview").innerHTML, new RegExp('width="' + size + '" height="' + height + '"'));
      actions(ui, mode).find(n => n.textContent === "JSON保存").fire("click");
      assert.equal(JSON.parse(await ui.downloads.get(mode + ".json").text()).size, size);
      assert.equal(app(ui.storage).get(mode + "-size").value, String(size));
    }
  });
  test(mode + ": invalid SVG width is rejected without modifying the previous design", async () => {
    const ui = app();
    const initial = ui.storage.get(key(mode));
    for (const size of [127, 2049, 512.5, null, "768"]) {
      await load(ui, mode, { format: key(mode), name: "Do not apply", size });
      assert.equal(ui.storage.get(key(mode)), initial);
      assert.match(ui.get(mode + "Status").textContent, /JSON を読み込めませんでした/);
    }
  });
}
