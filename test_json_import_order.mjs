import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import assert from "node:assert/strict";
import test from "node:test";

const page = readFileSync(new URL("./index.html", import.meta.url), "utf8");
const start = page.indexOf("function buildActions(");
const end = page.indexOf("function exportPng(", start);
assert.ok(start >= 0 && end > start);
const el = (tag) => ({
  tag, children: [], events: {},
  appendChild(node) { this.children.push(node); },
  append(...nodes) { this.children.push(...nodes); },
  addEventListener(event, callback) { this.events[event] = callback; },
});
const build = runInNewContext(page.slice(start, end) + "\nbuildActions", {el});

function setup(format = "avatar") {
  const applied = [];
  const statuses = [];
  const container = el("div");
  build(container, format, {presets: [], defaults: {format}, validateLoaded(x) {
    if (!Number.isInteger(x.seed)) throw new Error("invalid seed");
  }, apply(x) { applied.push(x.seed); }, status(x) { statuses.push(x); }});
  const input = container.children.at(-1).children.at(-1);
  assert.equal(input.tag,"input");
  function select() {
    let resolve, reject;
    const read = new Promise((ok, fail) => { resolve = ok; reject = fail; });
    input.files = [{text: () => read}];
    input.value = "selection.json";
    const done = input.events.change();
    return {done, finish(seed) { resolve(JSON.stringify({format,seed})); }, reject};
  }
  return {applied,statuses,input,select};
}
test("older successful read cannot overwrite the last selected JSON", async () => {
  const form=setup();
  const old=form.select(), latest=form.select();
  latest.finish(2); await latest.done;
  old.finish(1); await old.done;
  assert.deepEqual(form.applied,[2]);
});
test("older read errors cannot replace current status", async () => {
  const form=setup();
  const old=form.select(), latest=form.select();
  latest.finish(2); await latest.done;
  old.reject(new Error("stale failure")); await old.done;
  assert.deepEqual(form.statuses,[]);
  assert.deepEqual(form.applied,[2]);
});
test("failed latest choice reports the error without applying the older file", async () => {
  const form=setup();
  const old=form.select(), latest=form.select();
  latest.finish("bad"); await latest.done;
  old.finish(1); await old.done;
  assert.match(form.statuses[0],/invalid seed/);
  assert.deepEqual(form.applied,[]);
});
test("each mode is independent and input permits the same file again while pending", async () => {
  const avatar=setup(), space=setup("space");
  const a=avatar.select(), s=space.select();
  assert.equal(avatar.input.value,"");
  assert.equal(space.input.value,"");
  a.finish(1); s.finish(2); await Promise.all([a.done,s.done]);
  assert.deepEqual(avatar.applied,[1]); assert.deepEqual(space.applied,[2]);
});
