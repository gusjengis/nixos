// Native messaging is local-only. No page scripts, browsing-history permission,
// debugging port, or external network endpoint is involved.
const HOST = "org.desktop_contexts.chromium";
let port;
let sequence = 0;
let queue = Promise.resolve();
let debounce;
const pending = new Map();
const handles = new Map();
const markerPrefix = chrome.runtime.getURL("identify.html");
const bootstrapPrefix = chrome.runtime.getURL("bootstrap.html");

function native(op, args = {}) {
  return new Promise((resolve, reject) => {
    const id = `extension-${++sequence}`;
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error("Native window identification timed out"));
    }, 10000);
    pending.set(id, {resolve, reject, timer});
    port.postMessage({id, op, ...args});
  });
}

async function remember() {
  await chrome.storage.session.set({handles: [...handles]});
}

async function identify(windowId, logicalId = crypto.randomUUID()) {
  const previous = (await chrome.tabs.query({windowId, active: true}))[0];
  const token = `context-window-${crypto.randomUUID()}`;
  const marker = await chrome.tabs.create({windowId, active: true,
    url: `${markerPrefix}?token=${token}`});
  try {
    const handle = await native("identify", {token});
    const result = {...handle, logicalId};
    handles.set(windowId, result);
    await remember();
    return result;
  } finally {
    // Never focus a different desktop window. Restore active tab only if user
    // hasn't selected something else during this short identification handshake.
    const active = (await chrome.tabs.query({windowId, active: true}))[0];
    if (active?.id === marker.id && previous) {
      await chrome.tabs.update(previous.id, {active: true}).catch(() => {});
    }
    await chrome.tabs.remove(marker.id).catch(() => {});
  }
}

async function snapshot() {
  const windows = (await chrome.windows.getAll({populate: true, windowTypes: ["normal"]}))
    .filter(w => !w.incognito);
  const result = [];
  for (const window of windows) {
    if (window.tabs?.length && window.tabs.every(t => (t.url || "").startsWith(bootstrapPrefix))) continue;
    const handle = handles.get(window.id) || await identify(window.id);
    // Identification changes tabs; query again rather than snapshotting marker.
    const tabs = await chrome.tabs.query({windowId: window.id});
    const ordinary = tabs.filter(t => ![markerPrefix, bootstrapPrefix].some(prefix => (t.url || "").startsWith(prefix)));
    if (!ordinary.length) throw new Error("Window has no restorable tabs");
    result.push({...handle, tabs: ordinary.sort((a, b) => a.index - b.index).map(t => ({
      url: t.pendingUrl || t.url || "chrome://newtab/", pinned: !!t.pinned, active: !!t.active
    }))});
  }
  for (const id of handles.keys()) {
    if (!windows.some(w => w.id === id)) handles.delete(id);
  }
  await remember();
  return result;
}

async function closeBootstrap() {
  for (const window of await chrome.windows.getAll({populate: true})) {
    for (const tab of window.tabs || []) {
      if ((tab.url || "").startsWith(bootstrapPrefix)) await chrome.tabs.remove(tab.id);
    }
  }
}

async function restore(saved, route) {
  if (!route) throw new Error("Browser bridge needs update; restart Chromium");
  let donor;
  for (let attempt = 0; attempt < 250; attempt++) {
    const windows = await chrome.windows.getAll({populate: true});
    donor = windows.find(w => !w.incognito && w.tabs?.some(t => (t.url || "").startsWith(bootstrapPrefix)))
      || (route.slot > 1 && windows.find(w => !w.incognito && w.tabs?.length));
    if (donor) break;
    await new Promise(resolve => setTimeout(resolve, 20));
  }
  if (!donor) throw new Error("Browser restore helper did not load");
  for (const [id, handle] of handles) {
    if (handle.logicalId === saved.id) {
      try {
        await chrome.windows.get(id);
        await closeBootstrap();
        return handle;
      } catch { handles.delete(id); }
    }
  }
  const token = `context-window-${crypto.randomUUID()}`;
  const marker = await chrome.tabs.create({windowId: donor.id, active: false,
    url: `${markerPrefix}?token=${token}`});
  let window;
  try {
    // Build the identity BEFORE the native window exists. Moving this loaded tab
    // into a new window gives Hyprland an unambiguous initial-title match.
    let ready = false;
    for (let attempt = 0; attempt < 250; attempt++) {
      const tab = await chrome.tabs.get(marker.id);
      if (tab.status === "complete" && tab.title === token) { ready = true; break; }
      await new Promise(resolve => setTimeout(resolve, 20));
    }
    if (!ready) throw new Error("Restore identification page did not load");
    await native("arm", {...route, token});
    window = await chrome.windows.create({tabId: marker.id, focused: false, type: "normal"});
    const identity = await native("identify", {token, initial: true});
    const handle = {...identity, logicalId: saved.id};
    handles.set(window.id, handle);
    await remember();
    for (let index = 0; index < saved.tabs.length; index++) {
      const tab = saved.tabs[index];
      await chrome.tabs.create({windowId: window.id, index, url: tab.url,
        pinned: tab.pinned, active: false});
    }
    await chrome.tabs.remove(marker.id);
    const tabs = await chrome.tabs.query({windowId: window.id});
    const active = saved.tabs.findIndex(t => t.active);
    await chrome.tabs.update(tabs[active < 0 ? 0 : active].id, {active: true});
    await closeBootstrap();
    return handle;
  } catch (error) {
    if (window) handles.delete(window.id);
    await remember();
    if (window) await chrome.windows.remove(window.id).catch(() => {});
    else await chrome.tabs.remove(marker.id).catch(() => {});
    await closeBootstrap().catch(() => {});
    throw error;
  }
}

function serial(work) {
  const next = queue.then(work);
  queue = next.catch(error => console.warn("Context browser:", error.message));
  return next;
}

function schedule() {
  clearTimeout(debounce);
  debounce = setTimeout(() => serial(async () => {
    const windows = await snapshot();
    port.postMessage({op: "save", windows});
  }), 500);
}

function connect() {
  port = chrome.runtime.connectNative(HOST);
  port.onMessage.addListener(message => {
    const waiting = pending.get(message.id);
    if (waiting) {
      clearTimeout(waiting.timer);
      pending.delete(message.id);
      if (message.error) waiting.reject(new Error(message.error));
      else waiting.resolve(message.result);
      return;
    }
    serial(async () => {
      try {
        const result = message.op === "capabilities" ? {quietRestore: 1}
          : message.op === "snapshot" ? await snapshot()
          : message.op === "restore" ? await restore(message.window, message.route)
          : (() => { throw new Error("Unknown browser request"); })();
        port.postMessage({id: message.id, result});
      } catch (error) {
        port.postMessage({id: message.id, error: error.message});
      }
    });
  });
  port.onDisconnect.addListener(() => {
    console.warn("Context browser bridge disconnected:", chrome.runtime.lastError?.message);
    for (const item of pending.values()) {
      clearTimeout(item.timer);
      item.reject(new Error("Native browser bridge disconnected"));
    }
    pending.clear();
    // Retry through an alarm, which also survives service worker suspension.
    chrome.alarms.create("reconnect", {delayInMinutes: 0.5});
  });
  schedule();
}

for (const event of [chrome.tabs.onCreated, chrome.tabs.onRemoved, chrome.tabs.onUpdated,
  chrome.tabs.onMoved, chrome.tabs.onActivated, chrome.tabs.onAttached, chrome.tabs.onDetached,
  chrome.windows.onCreated, chrome.windows.onRemoved, chrome.windows.onFocusChanged]) {
  event.addListener(schedule);
}
chrome.alarms.onAlarm.addListener(alarm => {
  if (alarm.name === "reconnect") connect();
  else schedule();
});
chrome.runtime.onStartup.addListener(() => schedule());
// Periodic reconciliation includes windows moved between contexts without a tab event.
chrome.alarms.create("checkpoint", {periodInMinutes: 0.5});
chrome.storage.session.get("handles").then(value => {
  for (const [id, handle] of value.handles || []) handles.set(id, handle);
  connect();
});
