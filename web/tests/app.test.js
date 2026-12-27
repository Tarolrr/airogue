// Executes the real web/app.js with a minimal fake DOM against a live server (AIROGUE_URL).
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const URL_ = process.env.AIROGUE_URL;
const TOKEN = process.env.AIROGUE_TOKEN;

function fakeDom() {
  const els = {};
  const mk = (id) => (els[id] ||= {
    id, children: [], hidden: false, textContent: "", className: "", style: {}, dataset: {}, listeners: {},
    clientWidth: 900, width: 0, height: 0,
    addEventListener(t, f) { this.listeners[t] = f; },
    replaceChildren(...c) { this.children = c; },
    hasAttribute() { return false; },
    closest() { return this; },
    getContext() { return ctx; },
  });
  const draws = [];
  const ctx = { setTransform() {}, fillRect() {}, fillText(ch, x, y) { draws.push(ch); }, set fillStyle(v) {}, set font(v) {}, set textAlign(v) {}, set textBaseline(v) {} };
  const docListeners = {};
  const document = {
    title: "", getElementById: mk, createElement: () => ({ textContent: "" }),
    addEventListener(t, f) { docListeners[t] = f; },
  };
  return { els, document, docListeners, draws };
}

test("app.js boots, renders a frame and reacts to keys", { skip: !URL_ && "AIROGUE_URL not set" }, async () => {
  const dom = fakeDom();
  const store = {};
  const sandbox = {
    document: dom.document, console, URLSearchParams,
    location: { search: TOKEN ? "?token=" + TOKEN : "" },
    localStorage: { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; } },
    sessionStorage: { getItem: () => null, setItem() {} },
    fetch: (u, o) => fetch(URL_ + u, o), EventSource: undefined,
    addEventListener() {}, innerHeight: 800, innerWidth: 1200, devicePixelRatio: 1,
  };
  sandbox.window = sandbox; sandbox.self = sandbox;
  vm.createContext(sandbox);
  const root = path.join(__dirname, "..");
  for (const f of ["client.js", "app.js"]) vm.runInContext(fs.readFileSync(path.join(root, f), "utf8"), sandbox, { filename: f });

  const wait = async (cond) => { for (let i = 0; i < 50 && !cond(); i++) await new Promise((r) => setTimeout(r, 50)); };
  await wait(() => dom.els.status && dom.els.status.textContent === "live");
  assert.equal(dom.els.status.textContent, "live");
  assert.ok(dom.els.title.textContent.length > 0);
  assert.ok(dom.draws.includes("@") && dom.draws.includes("#"), "map was drawn");
  assert.match(dom.els.counter.textContent, /0\/\d+ · turn 0/);
  assert.ok(dom.els.messages.children.length >= 1);

  const before = dom.draws.length;
  dom.docListeners.keydown({ key: "ArrowRight", preventDefault() {} });
  await wait(() => /turn 1/.test(dom.els.counter.textContent));
  assert.match(dom.els.counter.textContent, /turn 1/);
  assert.ok(dom.draws.length > before, "redrawn after the move");
  assert.ok(store["airogue-session"], "session id remembered for resume");
});
