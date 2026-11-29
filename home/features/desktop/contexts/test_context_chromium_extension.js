// Run with node --test test_context_chromium_extension.js; no npm dependencies.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {randomUUID} = require("node:crypto");
const {test} = require("node:test");

function fixture() {
  let nextWindow = 10, nextTab = 100;
  const windows = new Map();
  const trace = [];
  const event = () => ({addListener() {}});
  const port = {onMessage: {addListener(fn) { this.receive = fn; }}, onDisconnect: event(),
    postMessage(message) {
      trace.push(message.op);
      if (message.op === "identify") queueMicrotask(() => port.onMessage.receive({
        id: message.id, result: {address: `0x${message.token}`, pid: 42}
      }));
      else if (message.op === "arm") queueMicrotask(() => port.onMessage.receive({id: message.id, result: null}));
    }};
  function reindex(window) { window.tabs.forEach((tab, index) => tab.index = index); }
  function findTab(id) {
    for (const window of windows.values()) {
      const tab = window.tabs.find(t => t.id === id);
      if (tab) return [window, tab];
    }
    throw new Error("Missing tab");
  }
  const tabs = {
    async create(options) {
      const window = windows.get(options.windowId);
      if (!window) throw new Error("Missing window");
      if (options.active) window.tabs.forEach(t => t.active = false);
      const tab = {id: nextTab++, windowId: window.id, url: options.url,
        active: !!options.active, pinned: !!options.pinned, status: "complete",
        title: options.url.includes("identify.html?") ? new URL(options.url).searchParams.get("token") : "Page"};
      window.tabs.splice(options.index ?? window.tabs.length, 0, tab);
      reindex(window);
      return {...tab};
    },
    async query(query) {
      return windows.get(query.windowId).tabs.filter(t => !query.active || t.active).map(t => ({...t}));
    },
    async get(id) { return {...findTab(id)[1]}; },
    async update(id, options) {
      const [window, tab] = findTab(id);
      if (options.active) window.tabs.forEach(t => t.active = false);
      Object.assign(tab, options);
    },
    async remove(id) {
      const [window, tab] = findTab(id);
      window.tabs = window.tabs.filter(t => t.id !== id);
      if (tab.active && window.tabs.length) window.tabs[0].active = true;
      reindex(window);
      if (!window.tabs.length) windows.delete(window.id);
    }
  };
  for (const name of ["onCreated", "onRemoved", "onUpdated", "onMoved", "onActivated", "onAttached", "onDetached"]) {
    tabs[name] = event();
  }
  const windowAPI = {
    async create(options) {
      const window = {id: nextWindow++, incognito: false, type: options.type || "normal", tabs: []};
      windows.set(window.id, window);
      if (options.tabId) {
        const [source, tab] = findTab(options.tabId);
        assert.equal(tab.status, "complete");
        assert.match(tab.title, /^context-window-/);
        assert.equal(trace.at(-1), "arm", "Route must be armed before window creation");
        source.tabs = source.tabs.filter(t => t.id !== tab.id);
        reindex(source);
        Object.assign(tab, {windowId: window.id, active: true});
        window.tabs = [tab];
        window.initialTitle = tab.title;
        trace.push("map");
      } else await tabs.create({windowId: window.id, url: options.url, active: true});
      return {...window, tabs: window.tabs.map(t => ({...t}))};
    },
    async get(id) {
      if (!windows.has(id)) throw new Error("Missing window");
      return windows.get(id);
    },
    async getAll(options = {}) { return [...windows.values()].filter(w => !options.windowTypes || options.windowTypes.includes(w.type)).map(w => ({...w})); },
    async remove(id) { windows.delete(id); },
    onCreated: event(), onRemoved: event(), onFocusChanged: event()
  };
  const chrome = {tabs, windows: windowAPI, runtime: {getURL: p => `chrome-extension://test/${p}`,
    connectNative: () => port, onStartup: event()},
    storage: {session: {async get() { return {}; }, async set() {}}},
    alarms: {create() {}, onAlarm: event()}};
  const context = vm.createContext({chrome, console, crypto: {randomUUID},
    setTimeout: () => 1, clearTimeout() {}});
  vm.runInContext(fs.readFileSync(path.join(__dirname, "chromium/background.js"), "utf8"), context);
  return {context, windows, chrome, trace, run: code => vm.runInContext(code, context),
    helper: () => chrome.windows.create({url: "chrome-extension://test/bootstrap.html", type: "popup"})};
}

test("snapshot preserves ordered/pinned/active tabs; identification cleans up marker", async () => {
  const f = fixture();
  const window = await f.chrome.windows.create({url: "https://example.com/first", type: "normal"});
  await f.chrome.tabs.create({windowId: window.id, url: "https://example.com/second", pinned: true, active: false});
  const result = await f.run("snapshot()");
  assert.equal(result.length, 1);
  assert.deepEqual(Array.from(result[0].tabs, t => t.url), ["https://example.com/first", "https://example.com/second"]);
  assert.equal(result[0].tabs[0].active, true);
  assert.equal(result[0].tabs[1].pinned, true);
  assert.equal(f.windows.get(window.id).tabs.length, 2);
  const again = await f.run("snapshot()");
  assert.equal(again[0].logicalId, result[0].logicalId);
});

test("incognito omitted; restoring same logical window twice does not duplicate it", async () => {
  const f = fixture();
  const privateWindow = await f.chrome.windows.create({url: "https://private.example", type: "normal"});
  f.windows.get(privateWindow.id).incognito = true;
  assert.equal((await f.run("snapshot()")).length, 0);
  f.context.saved = {id: randomUUID(), tabs: [
    {url: "https://example.com/pinned", pinned: true, active: false},
    {url: "https://example.com/active", pinned: false, active: true}
  ]};
  await f.helper();
  const first = await f.run("restore(saved, {runtime:'test', slot:1})");
  await f.helper();
  const second = await f.run("restore(saved, {runtime:'test', slot:1})");
  assert.equal(first.address, second.address);
  assert.equal(f.windows.size, 2);
  const restored = [...f.windows.values()].find(w => !w.incognito);
  assert.equal(restored.tabs.length, 2);
  assert.equal(restored.tabs[0].pinned, true);
  assert.equal(restored.tabs[1].active, true);
});

test("failed reconstruction removes only its own partial window", async () => {
  const f = fixture();
  const user = await f.chrome.windows.create({url: "https://keep.example", type: "normal"});
  f.context.saved = {id: randomUUID(), tabs: [{url: "https://fail.example", active: true}]};
  await f.helper();
  const original = f.chrome.tabs.create;
  f.chrome.tabs.create = async options => {
    if (options.url === "https://fail.example") throw new Error("Create failed");
    return original(options);
  };
  await assert.rejects(f.run("restore(saved, {runtime:'test', slot:1})"), /Create failed/);
  assert.equal(f.windows.size, 1);
  assert.ok(f.windows.has(user.id));
});

test("cold-start bootstrap never enters snapshots and closes after restore", async () => {
  const f = fixture();
  await f.helper();
  assert.equal((await f.run("snapshot()")).length, 0);
  f.context.saved = {id: randomUUID(), tabs: [{url: "https://example.com", pinned: false, active: true}]};
  await f.run("restore(saved, {runtime:'test', slot:1})");
  assert.equal(f.windows.size, 1);
  assert.equal((await f.run("snapshot()"))[0].tabs[0].url, "https://example.com");
  assert.ok(f.trace.indexOf("arm") < f.trace.indexOf("map"));
});
