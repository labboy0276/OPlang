// What tests/browser.sh starts, in real browsers. Usage: browser.mjs chrome folder firefox parts
import { execFileSync, spawn } from "node:child_process";
import { createHash, randomBytes } from "node:crypto";
import http from "node:http";
import net from "node:net";
import { readFileSync, rmSync, writeFileSync } from "node:fs";
const [chromeAt, S] = process.argv.slice(2), [A, B, EDIT] = [19444, 19445, 19446].map(p => `http://127.0.0.1:${p}`);
const sleep = ms => new Promise(r => setTimeout(r, ms));
// Which browser the checks are in now.
let using = "Chrome";
const chrome = spawn(chromeAt, ["--headless=new", "--remote-debugging-port=19447", `--user-data-dir=${S}/chrome`, "--no-first-run", "--disable-gpu", "about:blank"], { stdio: ["ignore", "ignore", "pipe"] });
let chromeSaid = "";
chrome.stderr.on("data", d => chromeSaid = (chromeSaid + d).slice(-9000));
let bad = 0, all = 0; const check = (name, ok, ...more) => { all++; if (!ok) { bad++; console.log("FAIL", `${using}:`, name, ...more); } };
// Whoever does not answer at all has to be named. Otherwise this only stops at the limit of tests/browser.sh, and nobody knows why.
let doing = "";
// A WebSocket of our own, with only what these checks use of one. That of Node 22 takes the mask of
// each message from 16386 random bytes, four at a time, and four does not divide that: from the 4098th
// message of a program on, over all its connections, the mask is zero. Chrome reads such a message.
// Firefox ends the connection for it, without a word, and every new one with the next message.
function socket(url) {
  const to = new URL(url), key = randomBytes(16).toString("base64"), tcp = net.connect(+to.port, to.hostname), me = { send: text => frame(1, Buffer.from(text)), close: () => { if (over) return; frame(8, Buffer.from([3, 232])); over = true; tcp.destroySoon(); me.onclose?.({ code: 1000, reason: "" }); } };
  let had = Buffer.alloc(0), open = false, over = false, parts = [];
  const end = (code, reason = "") => { if (over) return; over = true; tcp.destroy(); me.onclose?.({ code, reason }); };
  const broke = why => { me.onerror?.({ message: why }); end(1006, why); };
  function frame(kind, body) {
    if (over) return;
    const n = body.length, size = n < 126 ? [n] : n < 65536 ? [126, n >> 8, n & 255] : [127, 0, 0, 0, 0, n >>> 24, n >>> 16 & 255, n >>> 8 & 255, n & 255];
    let mask; do mask = randomBytes(4); while (!mask.readUInt32BE());
    const out = Buffer.concat([Buffer.from([128 | kind, 128 | size[0], ...size.slice(1)]), mask, body]);
    for (let i = 0, at = out.length - n; i < n; i++) out[at + i] ^= mask[i & 3];
    tcp.write(out);
  }
  function frames() {
    while (!over && had.length >= 2) {
      let n = had[1] & 127, at = 2;
      if (n === 126) { if (had.length < 4) return; n = had.readUInt16BE(2); at = 4; } else if (n === 127) { if (had.length < 10) return; n = Number(had.readBigUInt64BE(2)); at = 10; }
      // No browser masks what it sends, and nothing here asks for what the three other bits are for.
      if (had[0] & 112 || had[1] & 128) return broke("a message that a browser does not send");
      if (had.length < at + n) return;
      const kind = had[0] & 15, last = had[0] & 128, body = had.subarray(at, at + n); had = had.subarray(at + n);
      if (kind === 8) return end(n >= 2 ? body.readUInt16BE(0) : 1005, body.subarray(2).toString());
      if (kind === 9) frame(10, body);
      if (kind > 2) continue;
      // A long one can come in pieces.
      parts.push(body); if (last) { const whole = Buffer.concat(parts).toString(); parts = []; me.onmessage?.({ data: whole }); }
    }
  }
  tcp.on("connect", () => tcp.write(`GET ${to.pathname}${to.search} HTTP/1.1\r\nHost: ${to.host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: ${key}\r\nSec-WebSocket-Version: 13\r\n\r\n`));
  tcp.on("data", more => {
    had = Buffer.concat([had, more]);
    if (open) return frames();
    const at = had.indexOf("\r\n\r\n"); if (at < 0) return;
    const head = had.subarray(0, at).toString("latin1").toLowerCase(), fits = createHash("sha1").update(key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest("base64").toLowerCase();
    if (!head.startsWith("http/1.1 101 ") || !head.includes(`sec-websocket-accept: ${fits}`)) return broke(`there is no WebSocket: ${head.slice(0, 200)}`);
    had = had.subarray(at + 4); open = true; me.onopen?.();
    // Whoever waited for this has not said yet where the messages go.
    setImmediate(frames);
  });
  tcp.on("error", e => broke(e.message)); tcp.on("close", () => end(1006, "the other side hung up"));
  return me;
}
// Until it is open. One that does not open says so here, and nobody waits for it.
const opened = (ws, who) => new Promise((yes, no) => { ws.onopen = yes; ws.onerror = e => no(new Error(`no connection to ${who}: ${e.message}`)); });
// What was asked of a browser, by number, until it has answered.
function questions(ws, who) {
  let n = 0, gone = false; const waits = new Map(), end = why => { gone = true; for (const w of waits.values()) w.no(Object.assign(new Error(`${who} is gone: ${why}`), { late: true, gone })); waits.clear(); };
  ws.onclose = e => end(`its connection was closed, ${e.code} ${e.reason}`); ws.onerror = e => end(`its connection broke, ${e.message ?? ""}`);
  const ask = (method, params) => new Promise((yes, no) => {
    if (gone) return no(Object.assign(new Error(`${who} is gone, before ${method}`), { late: true }));
    const id = ++n, late = setTimeout(() => { waits.delete(id); no(Object.assign(new Error(`${who} gave no answer in 60 s to ${method} ${JSON.stringify(params).slice(0, 400)}`), { late: true })); }, 60000);
    waits.set(id, { yes: d => { clearTimeout(late); waits.delete(id); yes(d); }, no: e => { clearTimeout(late); no(e); } });
    ws.send(JSON.stringify({ id, method, params }));
  });
  return { ask, got: d => waits.get(d.id)?.yes(d) };
}
const fetch = (to, how = {}) => globalThis.fetch(to, { signal: AbortSignal.timeout(20000), ...how });
const post = (at, path, body = "") => fetch(at + path, { method: "POST", body, redirect: "manual", headers: { "content-type": "application/x-www-form-urlencoded" } });
const until = run => async (e, ms = 3000) => { const from = performance.now(); while (performance.now() - from < ms) { if (await run(e)) return Math.round(performance.now() - from); await sleep(10); } return false; };
const open = url => using === "Chrome" ? openChrome(url) : openFirefox(url);
async function openChrome(url) {
  const t = await (await fetch(`http://127.0.0.1:19447/json/new?${encodeURIComponent(url)}`, { method: "PUT" })).json();
  const ws = socket(t.webSocketDebuggerUrl); await opened(ws, "a page in Chrome");
  const all = questions(ws, "Chrome"), logs = [], asked = [];
  ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id) all.got(d);
    else if (d.method === "Runtime.exceptionThrown") logs.push(d.params.exceptionDetails.exception?.description ?? "?");
    else if (d.method === "Log.entryAdded") logs.push(`${d.params.entry.text} ${d.params.entry.url ?? ""}`);
    else if (d.method === "Network.requestWillBeSent") asked.push(d.params.request.method + " " + d.params.request.url); };
  const send = async (method, params = {}) => { const d = await all.ask(method, params); return d.result ?? d.error; };
  for (const d of ["Runtime", "Log", "Network", "Page"]) await send(d + ".enable");
  const run = async e => (await send("Runtime.evaluate", { expression: e, awaitPromise: true, returnByValue: true })).result?.value;
  return { send, run, until: until(run), logs, asked };
}

// Firefox speaks WebDriver BiDi, and not the language of Chrome. This does for it what the
// checks ask of Chrome.
let fox;
async function startFirefox() {
  // Without these two, nobody can read what a page has copied, or say how dark the computer is.
  writeFileSync(S + "/firefox/user.js", 'user_pref("dom.events.testing.asyncClipboard", true);\nuser_pref("intl.accept_languages", "en-US");\n');
  const it = spawn("firefox", ["--headless", "--no-remote", "--remote-debugging-port=19449", "--profile", S + "/firefox", "about:blank"], { stdio: ["ignore", "ignore", "pipe"], env: { ...process.env, MOZ_REMOTE_ALLOW_SYSTEM_ACCESS: "1" } });
  let said = ""; it.stderr.on("data", d => said = (said + d).slice(-9000));
  for (const end = Date.now() + 60000; !said.includes("BiDi listening") && Date.now() < end && it.exitCode === null;) await sleep(50);
  if (!said.includes("BiDi listening")) { it.kill(); throw new Error(`Firefox does not answer. It ended with ${it.exitCode}, and said: ${said.slice(-2000)}`); }
  const ws = socket("ws://127.0.0.1:19449/session"), tabs = new Map(); await opened(ws, "Firefox");
  const all = questions(ws, "Firefox");
  ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id) return all.got(d);
    const at = d.params?.context ?? d.params?.source?.context, tab = tabs.get(at); if (!tab) return;
    if (d.method === "log.entryAdded" && d.params.level === "error") tab.logs.push(d.params.text);
    if (d.method === "network.beforeRequestSent") tab.asked.push(d.params.request.method + " " + d.params.request.url); };
  const ask = async (method, params = {}) => { const d = await all.ask(method, params); if (d.type === "error") throw new Error(`${method}: ${d.error}: ${d.message}`); return d.result; };
  // A page that goes away in between has no answer, as in Chrome.
  const run = async (context, e) => { const d = await ask("script.evaluate", { target: { context }, expression: `(async () => JSON.stringify(await (0, eval)(${JSON.stringify(e)})))()`, awaitPromise: true }).catch(e => { if (e.late) throw e; }); return d?.result?.type === "string" ? JSON.parse(d.result.value) : undefined; };
  await ask("session.new", { capabilities: {} }); await ask("session.subscribe", { events: ["log.entryAdded", "network.beforeRequestSent"] });
  const settings = (await ask("browsingContext.getTree", { "moz:scope": "chrome" })).contexts[0].context;
  const dark = on => ask("script.evaluate", { target: { context: settings }, expression: `Services.prefs.setIntPref("layout.css.prefers-color-scheme.content-override", ${on ? 0 : 1})`, awaitPromise: false });
  // How it ended is known a moment later.
  return { it, ask, run, tabs, dark, last: async () => { await sleep(1000); return `Firefox ended with ${it.exitCode ?? it.signalCode ?? "nothing yet"}, and said: ${said.slice(-6000)}`; } };
}
// One tab at a time comes to the front. When two want that at once, Firefox 161 sometimes never answers one of them.
let front = Promise.resolve();
const inFront = make => { const mine = front.then(make); front = mine.catch(() => {}); return mine; };
async function openFirefox(url) {
  const { ask, tabs, dark } = fox, context = await inFront(async () => { const { context } = await ask("browsingContext.create", { type: "tab" }); await ask("browsingContext.activate", { context }); return context; }), contexts = [context], tab = { logs: [], asked: [] }; tabs.set(context, tab);
  const keys = { ArrowUp: "\uE013", ArrowDown: "\uE015" }, type = actions => ask("input.performActions", { context, actions: [{ type: "key", id: "keys", actions }] });
  const press = key => [{ type: "keyDown", value: key }, { type: "keyUp", value: key }];
  const does = {
    "Input.insertText": p => type([...p.text].flatMap(press)),
    "Input.dispatchKeyEvent": p => { if (p.modifiers !== 1 || !keys[p.key]) throw new Error(`no such key here: ${p.key}`); return type([{ type: "keyDown", value: "\uE00A" }, ...press(keys[p.key]), { type: "keyUp", value: "\uE00A" }]); },
    // Whoever leaves before the styles are there makes Firefox say that they failed. So a page gets to its end first.
    "Page.navigate": async p => { await until(run)("document.readyState === 'complete'"); return ask("browsingContext.navigate", { context, url: p.url, wait: "interactive" }); },
    "Page.reload": () => ask("browsingContext.reload", { context, wait: "interactive" }),
    "Page.bringToFront": () => inFront(() => ask("browsingContext.activate", { context })),
    "Browser.setPermission": p => ask("permissions.setPermission", { descriptor: p.permission, state: p.setting, origin: p.origin }),
    "Browser.grantPermissions": () => {},
    "Emulation.setGeolocationOverride": p => ask("emulation.setGeolocationOverride", { coordinates: p, contexts }),
    "Emulation.setTimezoneOverride": p => ask("emulation.setTimezoneOverride", { timezone: p.timezoneId, contexts }),
    "Emulation.setEmulatedMedia": p => dark(p.features[0].value === "dark"),
  };
  const send = async (method, params = {}) => { if (!does[method]) throw new Error(`nothing does ${method} in Firefox`); return does[method](params); }, run = e => fox.run(context, e);
  // Going there can fail, and then a check says so.
  await ask("browsingContext.navigate", { context, url, wait: "interactive" }).catch(() => {});
  return { send, run, until: until(run), ...tab, close: () => ask("browsingContext.close", { context }) };
}
async function talk() {
  await post(A, "/clear"); await post(A, "/say", "text=first");
  // Someone who is there already. When nobody is, the server begins to listen to others, and then asks once more.
  await fetch(A + "/", { headers: { accept: "text/event-stream" } }); await sleep(600);
  const p = await open(A + "/"); await p.until("document.readyState === 'complete'"); await sleep(600);
  check("nothing is asked twice when the page is new", p.asked.filter(a => a === `GET ${A}/`).length <= 2, p.asked);
  await p.run("document.querySelector('[name=text]').focus(); window.kept = document.querySelector('li')");
  await p.send("Input.insertText", { text: "half a sen" });
  await post(A, "/say", "text=second"); let ms = await p.until("document.querySelectorAll('li').length === 2");
  check("a message of someone else", ms !== false);
  check("what someone types stays, and has the cursor", await p.run("document.activeElement.name === 'text' && document.activeElement.value === 'half a sen'"));
  check("the old message is the same element", await p.run("window.kept.isConnected && window.kept.textContent === 'first'"));
  await post(B, "/say", "text=from+the+other"); ms = await p.until("document.body.textContent.includes('from the other')");
  check("a message through another server", ms !== false);
  let before = p.asked.length; await post(A, "/other"); await sleep(500);
  check("a change that this page does not show", p.asked.length === before, p.asked.slice(before));
  await p.run("window.stays = 1; document.querySelector('[action=\"/say\"] button').click()");
  check("sending without a new page", await p.until("document.body.textContent.includes('half a sen') && document.querySelector('[name=text]').value === ''") !== false && await p.run("window.stays") === 1);
  await p.run("document.querySelector('[name=text]').value = 'bad'; document.querySelector('[action=\"/say\"] button').click()");
  check("an error is shown, and what was typed stays", await p.until("document.querySelector('[data-op-said]')?.textContent === 'Not that word.'") !== false && await p.run("document.querySelector('[name=text]').value") === "bad");
  await p.run("document.querySelector('[name=text]').value = 'one'; document.querySelector('[action=\"/say\"] button').click(); document.querySelector('[name=text]').value = 'next'"); await sleep(400);
  check("what is typed while sending stays", await p.run("document.querySelector('[name=text]').value") === "next");
  check("and the error is gone", await p.run("!document.querySelector('[data-op-said]')"));
  await p.run("document.querySelector('[action=\"/say\"] button').click(); document.querySelector('[action=\"/say\"] button').click()"); await sleep(500);
  check("clicking twice sends once", await p.run("[...document.querySelectorAll('li')].filter(l => l.textContent === 'next').length") === 1);
  await post(A, "/say", "text=%3Cimg+src%3Dx+onerror%3Dwindow.hacked%3D1%3E"); await p.until("document.body.textContent.includes('<img')");
  check("markup in a message stays text", await p.run("!window.hacked && !document.querySelector('li img')"));
  await p.run("document.querySelector('[name=q]').focus()"); await p.send("Input.insertText", { text: "first" });
  check("a search while typing", await p.until("document.querySelectorAll('li').length === 1 && location.search === '?q=first'") !== false, await p.run("location.href"));
  check("no script but ours", await p.run("(() => { const s = document.createElement('script'); s.textContent = 'window.other = 1'; document.body.append(s); return window.other === undefined })()"));
  await post(A, "/clear"); check("rows that go along with others", await p.until("document.querySelectorAll('li').length === 0") !== false);
  await p.run("document.querySelector('[popovertarget]').click()"); check("a menu without a script", await p.run("document.querySelector('#more').matches(':popover-open')"));
  await p.run("document.querySelector('#away').click()"); check("a redirect to another site", await p.until("location.host === 'example.com' || location.protocol === 'chrome-error:'") !== false, await p.run("location.href"));
  return p;
}
async function sort() {
  await post(A, "/empty");
  for (const t of ["one", "two", "three"]) await post(A, "/add", "title=" + t);
  const p = await open(A + "/board"); await p.until("document.readyState === 'complete' && document.querySelectorAll('li').length === 3"); await sleep(300);
  const is = want => p.until(`[...document.querySelectorAll('ol')].map(l => [...l.children].map(i => i.firstChild.nodeValue).join()).join(';') === '${want}'`);
  const saved = async want => { for (let i = 0; i < 40; i++) { const h = await (await fetch(A + "/board")).text(); const now = h.split("<ol").slice(1).map(l => [...l.matchAll(/<li>(\w+)/g)].map(m => m[1]).join()).join(";"); if (now === want) return true; await sleep(25); } return false; };
  await p.run(`window.drag = async (from, to, low) => { const f = [...document.querySelectorAll('li')].find(l => l.textContent === from), g = [...document.querySelectorAll('li')].find(l => l.textContent === to) ?? document.querySelector(to), data = new DataTransfer(), b = g.getBoundingClientRect();
    const fire = (at, type) => at.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer: data, clientX: b.left + 5, clientY: low ? b.bottom - 1 : b.top + 1 }));
    fire(f, 'dragstart'); fire(g, 'dragover'); fire(g, 'drop'); fire(f, 'dragend'); }`);
  await p.run("drag('three', 'one')"); check("to the top", await is("three,one,two;") !== false && await saved("three,one,two;"));
  await p.run("drag('one', '#done')"); check("into an empty list", await is("three,two;one") !== false && await saved("three,two;one"), await p.run("document.body.innerHTML"));
  await p.run("drag('three', 'one', true)"); check("to the end of another list", await saved("two;one,three"));
  await p.run("[...document.querySelectorAll('li')].find(l => l.textContent === 'three').focus()");
  await p.send("Input.dispatchKeyEvent", { type: "keyDown", key: "ArrowUp", modifiers: 1 }); check("with the keys", await saved("two;three,one"));
  check("and it keeps the focus", await p.run("document.activeElement.textContent") === "three");
  await post(A, "/add", "title=four"); await p.until("document.body.textContent.includes('four')"); check("also when someone else changes the list", await p.run("document.activeElement.textContent") === "three");
  await post(A, "/drop", "title=four"); await is("two;three,one");
  await p.send("Input.dispatchKeyEvent", { type: "keyDown", key: "ArrowUp", modifiers: 1 }); check("with the keys to the other list", await saved("two,three;one"));
  for (let i = 0; i < 4; i++) await p.send("Input.dispatchKeyEvent", { type: "keyDown", key: i % 2 ? "ArrowDown" : "ArrowUp", modifiers: 1 });
  await p.send("Input.dispatchKeyEvent", { type: "keyDown", key: "ArrowUp", modifiers: 1 }); 
  const last = await saved("three,two;one") && await is("three,two;one") !== false, seen = async () => [await p.run("[...document.querySelectorAll('ol')].map(l => [...l.children].map(i => i.firstChild.nodeValue).join()).join(';') + ' focus: ' + document.activeElement.nodeName + document.activeElement.textContent + ' busy: ' + document.querySelector('form').dataset.opBusy + ' said: ' + document.querySelector('[data-op-said]')?.textContent"), (await (await fetch(A + "/board")).text()).split("<ol").slice(1).map(l => [...l.matchAll(/<li>(\w+)/g)].map(m => m[1]).join()).join(";")];
  check("quickly after each other, the last one counts", last, last || [await seen(), await sleep(3000), await seen()]);
  return p;
}
// Scripts of others. One of them tries everything to get out.
async function caged() {
  const hits = [], evil = http.createServer((q, r) => { hits.push(q.url); r.setHeader("access-control-allow-origin", "*"); r.end("evil"); }).listen(19448, "127.0.0.1");
  const p = await open(A + "/"); await p.until("document.readyState === 'complete'"); await p.run(`fetch("/me", { method: "POST", redirect: "manual" }).then(() => 1)`);
  // What the script is after has to be there, or a check that it does not get it says nothing.
  check("the page itself can show a picture of the site", await p.run(`new Promise(r => { const i = new Image(); i.onload = () => r(true); i.onerror = () => r(false); i.src = "/picture"; })`));
  check("the visitor has a cookie", await p.run(`fetch("/me").then(r => r.text())`) === "ann");
  await p.send("Page.navigate", { url: A + "/cages?token=not-for-others" });
  check("the cage gives something back", await p.until("document.querySelector('[data-op-given]')?.value", 25000) !== false);
  const out = JSON.parse(await p.run("document.querySelector('[data-op-given]').value || '{}'"));
  check("it gets what the page gives it, whatever is in there", out.got === 'only-this <"&>', out.got);
  check("it does not hear at which address the page is", out.from === A + "/", out.from);
  for (const n of ["page", "cookies", "storage", "site", "post", "picture of the site", "fetch", "socket", "picture", "top", "camera", "worker"]) check(`a script in a cage: ${n}`, out[n] === "refused", out[n]);
  // A browser can also refuse it with an error.
  check("a script in a cage: popup", ["null", "refused"].includes(out.popup), out.popup);
  await sleep(700); check("nothing got out", !hits.length, hits);
  check("the page is still there", await p.run("location.pathname") === "/cages");
  check("and nothing was saved in the name of the visitor", !(await (await fetch(A + "/")).text()).includes("stolen"));
  const alone = to => fetch(A + "/_op/guest/steal", { headers: to ? { "sec-fetch-dest": to } : {} }).then(r => r.status);
  check("a cage is no page of its own", (await Promise.all(["iframe", "document", "embed"].map(alone))).join() === "200,404,404");
  const fake = await p.run("(() => { const was = document.querySelector('[data-op-given]').value; postMessage({ gives: 'x' }, '*'); return new Promise(r => setTimeout(() => r(document.querySelector('[data-op-given]').value === was), 200)); })()");
  check("only the cage itself fills in its field", fake);
  evil.close();
  return p;
}
// What is in a cage can only be looked at from there.
async function within(name, expression, nth = 0) {
  const is = url => url.includes(`/_op/guest/${name}?`);
  if (using === "Firefox") {
    const all = [], look = c => { if (is(c.url)) all.push(c.context); c.children?.forEach(look); };
    (await fox.ask("browsingContext.getTree")).contexts.forEach(look);
    return all[nth] && fox.run(all[nth], expression);
  }
  const all = (await (await fetch("http://127.0.0.1:19447/json")).json()).filter(t => t.type === "iframe" && is(t.url));
  if (!all[nth]) return;
  // One that goes away in between has no answer.
  const ws = socket(all[nth].webSocketDebuggerUrl); if (!await opened(ws, "a frame in Chrome").then(() => true, () => false)) return;
  const all_of = questions(ws, "a frame in Chrome"); ws.onmessage = m => all_of.got(JSON.parse(m.data));
  const v = await all_of.ask("Runtime.evaluate", { expression, returnByValue: true }).then(d => d.result?.result?.value, e => { if (!e.gone) throw e; }); ws.close(); return v;
}
const soon = async f => { for (let i = 0; i < 100; i++) { const v = await f(); if (v) return v; await sleep(50); } };
async function ready() {
  // The map has the origin of the site, so it is not apart in here.
  const p = await open(A + "/map"), map = e => p.run(`(() => { const document = window.document.querySelector("iframe")?.contentDocument; return document && (${e}); })()`);
  check("a map shows its places", await soon(() => map("[...document.querySelectorAll('.mark')].map(m => m.textContent).join() === 'Utrecht,Gent' && document.querySelectorAll('img').length > 3")));
  check("and says which site asks for its pictures", await map("document.referrer !== '' && document.defaultView.origin !== 'null'"));
  check("nobody else's script runs in there", await map("(() => { const s = document.createElement('script'); s.textContent = 'window.bad = 1'; document.body.append(s); return document.defaultView.bad === undefined; })()"));
  await map("document.querySelectorAll('.mark')[1].click()");
  check("and a click on one chooses it", await p.until("document.querySelector('#is').textContent === 'Gent'") !== false);
  // From the second page on, our script for pages without a connection is in between.
  await p.until("navigator.serviceWorker?.controller", 10000); await p.send("Page.reload"); await sleep(300);
  check("a cage is there with that script too", await p.run("!!navigator.serviceWorker.controller") && await soon(() => map("document.querySelectorAll('.mark').length === 2")));
  await p.send("Page.navigate", { url: A + "/map/far" });
  check("a place that is far too far away does not stop the map", await soon(() => map("document.querySelectorAll('.mark').length === 1")));
  await p.send("Page.navigate", { url: A + "/chart" });
  check("a chart has a bar for each number", await soon(() => within("chart", "document.querySelectorAll('rect').length === 2 && document.querySelector('table').innerText.includes('June')")));
  await p.send("Page.navigate", { url: A + "/write" });
  check("the editor shows the text", await soon(() => within("editor", "document.querySelector('[contenteditable] h2')?.textContent === 'Old'")));
  await within("editor", `(() => { const e = document.querySelector('[contenteditable]'); e.innerHTML = '<h2>New *one*</h2><p>a <b>b</b> <i>c</i><script>x</scr' + 'ipt></p><ul><li>d</li><li></li><li>f</li></ul><p># e</p><p>1. g</p><p><b><i>h</i></b> <i>i <b>j</b></i><b>k<i>l</i></b></p><blockquote>m<br><br>n</blockquote><table><tr><th>A</th><th>x|y</th></tr><tr><td><b>1</b></td><td></td></tr></table>'; e.dispatchEvent(new Event('input')); })()`);
  await p.until("document.querySelector('[data-op-given]').value.includes('New')"); await p.run("document.querySelector('button').click()"); await p.until("document.querySelector('article')");
  const html = await p.run("document.querySelector('article').innerHTML");
  check("and the server makes the same page out of it", html === "<h2>New *one*</h2><p>a <strong>b</strong> <em>c</em>x</p><ul><li>d</li><li></li><li>f</li></ul><p># e</p><p>1. g</p><p><strong><em>h</em></strong> <em>i <strong>j</strong></em><strong>k<em>l</em></strong></p><blockquote>m<br><br>n</blockquote><table><thead><tr><th>A</th><th>x|y</th></tr></thead><tbody><tr><td><strong>1</strong></td><td></td></tr></tbody></table>", html);
  return p;
}
async function people() {
  const p = await open(A + "/join"); await p.until("document.readyState === 'complete'");
  check("without the work, a form is refused", (await post(A, "/join", "name=bot")).status === 403);
  const from = performance.now(); await p.run("document.querySelector('button').click()"); const done = await p.until("document.body.textContent.includes('Welcome, ann')", 30000), ms = Math.round(performance.now() - from);
  check("a browser does the work", done !== false, await p.run("document.body.textContent")); console.log(`     the work of a form took ${ms} ms`);
  await p.send("Page.navigate", { url: A + "/join" }); await p.until("document.readyState === 'complete' && document.querySelector('button')");
  await p.run("{ const now = Date.now; Date.now = () => now() - 3600000; } document.querySelector('[name=name]').value = 'late'; document.querySelector('button').click()");
  check("also when its clock is an hour behind", await p.until("document.body.textContent.includes('Welcome, late')", 30000) !== false, await p.run("document.body.innerText"));
  // As two people do who send it in the same second.
  const both = await Promise.all([0, 1].map(async () => { const q = await open(A + "/join"); await q.until("document.readyState === 'complete' && document.querySelector('button')"); return q; })), moment = Date.now();
  await Promise.all(both.map(q => q.run(`Date.now = () => ${moment}; document.querySelector('button').click()`)));
  check("two in the same second both get in", (await Promise.all(both.map(q => q.until("document.body.textContent.includes('Welcome, ann')", 30000)))).every(ms => ms !== false) && !both.some(q => q.logs.some(l => l.includes("403"))), both.map(q => q.logs));
  await p.send("Page.bringToFront"); await p.send("Page.navigate", { url: A + "/near" }); await p.until("document.readyState === 'complete' && document.querySelector('[data-op-locate]')"); await sleep(200);
  await p.send("Browser.setPermission", { permission: { name: "geolocation" }, setting: "denied", origin: A });
  await p.run("document.querySelector('button').click()"); check("who does not say where they are, hears that it did not work", await p.until("document.querySelector('[data-op-said]')?.textContent === 'We could not find out.'") !== false);
  await p.send("Browser.setPermission", { permission: { name: "geolocation" }, setting: "granted", origin: A });
  await p.send("Emulation.setGeolocationOverride", { latitude: 52.5, longitude: 5.25, accuracy: 1 });
  // In the same list, so that what the browser says after this is still heard.
  p.logs.splice(0, Infinity, ...p.logs.filter(l => !/403 .*\/join$/.test(l) || !(p.once = !p.once)));
  await p.run("document.querySelector('button').click()"); check("a button fills in where someone is", await p.until("document.querySelector('#is').textContent.startsWith('52.5 5.25')") !== false, await p.run("document.body.innerText"));
  return p;
}
// The second server ends here, so this comes last, and is for all browsers at once.
async function offline(browsers) {
  const pages = [];
  for (using of browsers) { const p = await open(B + "/chart"); await p.until("navigator.serviceWorker?.controller", 10000); pages.push(p); }
  execFileSync("docker", ["exec", "oplang-browser-app", "bash", "-c", "kill -9 $(cat /tmp/second)"]);
  for (const [i, p] of pages.entries()) {
    using = browsers[i]; await p.send("Page.navigate", { url: B + "/board" }).catch(() => {});
    check("without a connection, there is a page for that", await p.until("document.querySelector('h1')?.textContent === 'No connection'") !== false, await p.run("document.body.innerText"));
    fine("offline", p.logs);
  }
}
async function pick() {
  await post(A, "/clear"); for (const t of ["ann", "bob"]) await post(A, "/say", "text=" + t);
  const p = await open(A + "/pick"); await p.until("document.readyState === 'complete'");
  const inside = (n, e) => within("pick", e, n);
  // Waits for what has to come, and not for a while: how long that takes is up to the computer.
  const comes = async is => { for (const end = Date.now() + 10000; Date.now() < end; await sleep(20)) if (await is()) return true; return false; };
  let all = []; await comes(async () => (all = await Promise.all([0, 1].map(n => inside(n, "document.body?.innerText")))).every(t => t?.trim()));
  const names = all.findIndex(t => t?.includes("ann")), yes = 1 - names;
  check("a cage shows what it gets", names >= 0 && all[yes].includes("yes"), all);
  await inside(names, "[...document.querySelectorAll('button')].find(b => b.textContent === 'bob').click()");
  check("a click in a cage is a search", await p.until("document.querySelector('#chosen').textContent === 'Chosen: bob' && location.search === '?who=bob'") !== false, await p.run("document.querySelector('#chosen').textContent"));
  await post(A, "/say", "text=cas");
  check("and it hears when something changes", await comes(async () => (await inside(names, "document.body.innerText"))?.includes("cas")));
  const given = "document.querySelector('[method=post] [data-op-given]')?.value";
  await inside(yes, "document.querySelectorAll('button')[1].click()"); const gave = await comes(async () => await p.run(given) === "no"); await sleep(200);
  check("a cage sends nothing by itself", gave && await p.run(given) === "no" && !(await (await fetch(A + "/")).text()).includes(">no<"));
  await p.run("document.querySelector('[method=post] button').click()");
  check("but a person can", await comes(async () => (await (await fetch(A + "/")).text()).includes(">no<")));
  check("and then it starts again", await comes(async () => await p.run(given) === "yes"), await p.run(given));
  await p.send("Page.navigate", { url: A + "/keep" });
  check("one with an address of its own can keep things, and still sees nothing of the page", await p.until("document.querySelector('[data-op-given]')?.value") !== false && await p.run("document.querySelector('[data-op-given]').value") === "1 refused ", await p.run("document.querySelector('[data-op-given]')?.value"));
  const film = await fetch(A + "/film/a%22b"), text = await film.text();
  check("a frame of another site", film.headers.get("content-security-policy").includes("frame-src https://www.youtube-nocookie.com") && text.includes('src="https://www.youtube-nocookie.com/embed/a%22b" sandbox="'), text);
  return p;
}
// What a chart and an editor look like in a dark part of a page and in a light one, and a
// frame of someone else, which stays as it was.
const LOOK = `(() => { const at = (e, what) => e && getComputedStyle(e)[what], first = document.querySelector("polyline, rect"); return first || document.querySelector("[contenteditable]") || document.querySelector("button") ? JSON.stringify([at(document.body, "color"), at(first, "color"), matchMedia("(prefers-color-scheme: dark)").matches]) : ""; })()`;
async function themes() {
  const p = await open(A + "/themes"), looks = async (name, n) => JSON.parse(await soon(() => within(name, LOOK, n)) || "[]");
  // Nobody says in which order the frames are listed, so each of them is one of the two.
  const both = async (name, from = [0, 1]) => (await Promise.all(from.map(n => looks(name, n)))).map(l => l.join(" ")).sort();
  if (process.env.PICTURES) await p.send("Emulation.setDeviceMetricsOverride", { width: 800, height: 1300, deviceScaleFactor: 1, mobile: false });
  for (const system of ["light", "dark"]) {
    await p.send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: system }] });
    await p.send("Page.reload"); await p.until("document.readyState === 'complete'"); await sleep(600);
    const lines = await both("lines"), bars = await both("chart"), texts = await both("editor"), pick = await both("pick");
    check(`a chart is as dark as what it is in, on a ${system} computer`, lines.join() === "rgb(203, 213, 225) rgb(59, 130, 246) true,rgb(51, 65, 85) rgb(37, 99, 235) false" && bars.join() === lines.join(), lines, bars);
    // What the browser itself takes for white letters.
    const white = using === "Chrome" ? "rgb(255, 255, 255)" : "rgb(251, 251, 254)";
    check(`and so is the editor, on a ${system} computer`, texts.join() === `rgb(0, 0, 0)  false,${white}  true`, texts);
    check(`a script of someone else has dark letters, on a ${system} computer`, pick.every(l => l.startsWith("rgb(0, 0, 0)")), pick);
    // Its frame is white then, so that they can be read. This is the same script.
    const own = await both("both");
    check(`unless the program says that it has colors for both, on a ${system} computer`, own[0].startsWith("rgb(0, 0, 0)") && own[1].startsWith(white), own);
    check("the name of each line is in the picture", await within("lines", "[...document.querySelectorAll('svg text')].filter(t => t.textContent.startsWith('Shop')).map(t => t.getBoundingClientRect()).filter(b => b.right <= innerWidth && b.bottom < innerHeight / 3).length") === 6);
    if (process.env.PICTURES) writeFileSync(`${process.env.PICTURES}/${system}.png`, Buffer.from((await p.send("Page.captureScreenshot", { captureBeyondViewport: true })).data, "base64"));
  }
  return p;
}
async function drawn() {
  await post(A, "/clear"); await post(A, "/say", "text=four");
  const p = await open(A + "/drawn"); await p.until("document.readyState === 'complete'"); await sleep(600);
  await p.run("window.kept = document.querySelector('#sizes')");
  const first = "(() => { const r = document.querySelectorAll('#sizes rect'); return [r.length, r[0].getBBox().width, getComputedStyle(r[0]).fill, document.querySelector('#sizes text').getBBox().width > 0].join(' '); })()";
  check("a drawing is there, in the color of the text", await p.run(first) === "1 4 rgb(1, 2, 3) true", await p.run(first));
  await post(A, "/say", "text=longer+text");
  check("and gets what is new by itself", await p.until("document.querySelectorAll('#sizes rect').length === 2") !== false && await p.run("window.kept.isConnected && document.querySelectorAll('#sizes rect')[1].getBBox().width") === 11, await p.run("document.querySelector('#sizes').outerHTML"));
  check("so does what an input suggests", await p.run("[...document.querySelector('[name=q]').list.options].map(o => o.value).join()") === "four,longer text");
  await p.run("document.querySelector('[name=q]').focus()"); await p.send("Input.insertText", { text: "lon" });
  check("which follows what someone types", await p.until("[...document.querySelector('[name=q]').list.options].map(o => o.value).join() === 'longer text'") !== false && await p.run("document.querySelector('[name=q]').value") === "lon");
  return p;
}
// What a button copies, and times that only a browser knows.
async function small() {
  const html = await (await fetch(A + "/small")).text();
  check("without the script, a time is what the program wrote", html.includes('datetime="2026-01-02T03:04:05Z">2026-01-02</time>'), html);
  const p = await open("about:blank"); await p.send("Emulation.setTimezoneOverride", { timezoneId: "Asia/Tokyo" });
  await p.send("Page.navigate", { url: A + "/small" }); await p.until("document.readyState === 'complete' && document.querySelector('#since')?.textContent.includes(':')");
  const is = id => p.run(`document.querySelector('#${id}').textContent`);
  check("a time in the zone of the visitor", /^Jan 2, 2026, 12:04\sPM$/.test(await is("local")), await is("local"));
  const first = await is("since"); check("a time that counts up", /^\d+:\d\d:\d\d$/.test(first) && await p.until(`document.querySelector('#since').textContent !== '${first}'`) !== false, first, await is("since"));
  check("but not below zero", await is("soon") === "0:00", await is("soon"));
  // The page comes again, with the text that the program wrote.
  await p.run("window.wrote = []; new MutationObserver(all => all.forEach(m => wrote.push(m.target.textContent))).observe(document.querySelector('#local'), { childList: true, characterData: true, subtree: true })");
  await p.run("document.querySelector('[name=n]').select()"); await p.send("Input.insertText", { text: "7" });
  check("and a new page changes neither", await p.until("document.querySelector('#times').textContent.startsWith('7')") !== false && /PM$/.test(await is("local")) && /:/.test(await is("since")) && await p.run("wrote.length") === 0, await is("times"), await p.run("wrote"));
  // Half a number, and one that only the route refuses.
  const field = "document.querySelector('[name=m]')", sent = what => p.asked.some(a => a.includes(what)), state = () => p.run(`[window.stays, location.search, ${field}.value, document.querySelector('#times').textContent.split(' ').slice(0, 2).join('+'), document.activeElement.name].join(' ')`);
  await p.run(`window.stays = 1; ${field}.focus()`); await p.send("Input.insertText", { text: "1" }); await sleep(600);
  check("what a field does not take is not sent while someone types", !sent("m=1") && await p.run(`${field}.validity.rangeUnderflow`) && await state() === "1 ?n=7&m= 1 7+0 m", p.asked.slice(-3), await state());
  await p.send("Input.insertText", { text: "5" }); check("and what it takes is", await p.until("document.querySelector('#times').textContent.startsWith('7 15 ')") !== false && await state() === "1 ?n=7&m=15 15 7+15 m", await state());
  await p.send("Input.insertText", { text: "0" }); for (let i = 0; i < 300 && !sent("m=150"); i++) await sleep(10);
  await sleep(500); check("what the route refuses then leaves the page as it is", sent("m=150") && await state() === "1 ?n=7&m=15 150 7+15 m", await state(), await p.run("document.body.innerText.slice(0, 200)"));
  await p.send("Page.bringToFront"); await p.send("Browser.grantPermissions", { origin: A, permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"] });
  const button = n => `document.querySelectorAll('button')[${n}]`, click = n => p.run(`${button(n)}.click()`);
  await click(0); check("a button copies a text, and says so", await p.until(`${button(0)}.textContent === 'Copied'`) !== false && await p.run("navigator.clipboard.readText()") === "a  b", await p.run("navigator.clipboard.readText()"));
  await click(0); check("and then it is as it was", await p.until(`${button(0)}.innerHTML === '<b>Copy</b>'`, 5000) !== false, await p.run(`${button(0)}.outerHTML`));
  await p.run("document.querySelector('#field').value = 'typed'"); await click(1);
  check("also what someone typed", await p.until(`${button(1)}.textContent === 'Copied'`) !== false && await p.run("navigator.clipboard.readText()") === "typed");
  await p.run("navigator.clipboard.writeText = () => Promise.reject(new Error('no'))"); await p.until(`${button(0)}.textContent === 'Copy' && ${button(1)}.textContent === 'Copy the field'`, 5000);
  await click(0); check("without the clipboard, the text is selected", await p.until("getSelection().toString().trim() === 'a b'") !== false && await p.run(`${button(0)}.textContent`) === "Copy", await p.run("getSelection().toString()"));
  return p;
}
// Names that a form has itself, and a server that has no answer for a moment.
async function odd() {
  const p = await open(A + "/odd"); await p.until("document.readyState === 'complete'"); await sleep(500);
  await p.run("window.stays = 1; for (const n of ['method', 'action', 'reset', 'children']) document.querySelector(`[name=${n}]`).value = n[0]; document.querySelector('button').click()");
  check("fields can have the names of what a form does", await p.until("document.querySelector('li')?.textContent === 'm a 7 r c' && document.querySelector('[name=action]').value === ''") !== false && await p.run("window.stays") === 1, await p.run("location.href + document.body.innerText"));
  check("and the form stays as it was", await p.run("document.querySelectorAll('#odd input').length") === 5);
  await p.run("{ let left = 2; const real = fetch; window.fetch = (...a) => left-- > 0 ? Promise.resolve(new Response('', { status: 503 })) : real(...a); }");
  await post(A, "/say", "text=after+a+while");
  check("a page that got no answer asks again", await p.until("document.body.textContent.includes('after a while')", 12000) !== false);
  await p.send("Page.navigate", { url: A + "/odd/search" }); await p.until("document.readyState === 'complete' && document.querySelector('#is')"); await sleep(200);
  await p.run("document.querySelector('[name=action]').focus()"); await p.send("Input.insertText", { text: "x" });
  check("also in a search", await p.until("document.querySelector('#is').textContent === 'x'") !== false, await p.run("location.href"));
  // The browser itself has something to say about an answer with 503.
  return { ...p, logs: p.logs.filter(l => !l.includes("503")) };
}
// Someone who signs out in another tab, and then looks at this one again.
async function left() {
  await post(A, "/clear"); await post(A, "/say", "text=private");
  const p = await open(A + "/"); await p.until("document.readyState === 'complete'"); await p.run(`fetch("/me", { method: "POST", redirect: "manual" }).then(() => 1)`);
  await p.send("Page.navigate", { url: A + "/mine" }); check("a page for one person", await p.until("document.querySelector('li')?.textContent === 'private'") !== false, await p.run("document.body.innerText")); await sleep(600);
  await p.run(`fetch("/leave", { method: "POST", redirect: "manual" }).then(() => 1)`);
  // A page in the background has no connection, and makes a new one when someone looks.
  const hide = on => p.run(`Object.defineProperty(document, "hidden", { value: ${on}, configurable: true }); document.dispatchEvent(new Event("visibilitychange"))`);
  await hide(true); await hide(false);
  check("whoever may not see a page any more does not go on seeing it", await p.until("document.readyState === 'complete' && !document.body.textContent.includes('private')", 8000) !== false, await p.run("document.body.innerText"));
  const before = p.asked.length; await sleep(2500); check("and then nothing asks on and on", !p.asked.slice(before).some(a => !a.includes("favicon")), p.asked.slice(before));
  // The browser itself has something to say about each answer with 404, and Firefox about a connection that is refused.
  return { ...p, logs: p.logs.filter(l => !/404|\/mine\.$/.test(l)) };
}
async function edit_and_look() {
  const file = S + "/edit/a.opl", edit = (a, b) => writeFileSync(file, readFileSync(file, "utf8").replace(a, b));
  // Another browser has changed it already.
  if (!readFileSync(file, "utf8").includes("Version one")) { edit(/Version \w+/, "Version one"); for (let i = 0; i < 300 && !(await fetch(EDIT + "/").then(r => r.text(), () => "")).includes("Version one"); i++) await sleep(100); }
  const p = await open(EDIT + "/"); check("the page", await p.until("document.body?.textContent.includes('Version one')") !== false, await p.run("document.body.innerHTML"));
  await sleep(500); edit("Version one", "Version two"); let ms = await p.until("document.body?.textContent.includes('Version two')", 30000);
  check("a change shows up by itself", ms !== false);
  edit("Version two", "Version {oops}"); await sleep(1500); check("with a mistake, the old one stays", (await (await fetch(EDIT + "/")).text()).includes("Version two"));
  edit("Version {oops}", "Version three"); check("and goes on once it is repaired", await p.until("document.body?.textContent.includes('Version three')", 30000) !== false);
  // A version that lacks a setting would end at once, so it does not take the place of the one before either.
  const env = S + "/edit/.env", word = () => fetch(EDIT + "/word").then(r => r.text(), () => ""), told = () => readFileSync(S + "/edit/said", "utf8").split("The version before this change goes on.").length;
  const comes = async is => { for (const end = Date.now() + 90000; Date.now() < end; await sleep(100)) if (await is()) return true; return false; };
  const before = told(); rmSync(env, { force: true });
  if (!readFileSync(file, "utf8").includes("settings")) edit(/$/, 'settings { word: Text }\nroute GET "/word" access public { return plain_text(settings.word) }\n');
  check("without a setting that it needs, the old one stays too", await comes(() => told() > before) && (await fetch(EDIT + "/").then(r => r.text(), () => "")).includes("Version three"), readFileSync(S + "/edit/said", "utf8").slice(-600));
  writeFileSync(env, `APP_WORD=${using}\n`); check("and the new one comes once the setting is there", await comes(async () => await word() === using), await word());
  const hide = on => p.run(`Object.defineProperty(document, "hidden", { value: ${on}, configurable: true }); document.dispatchEvent(new Event("visibilitychange"))`);
  await sleep(500); await hide(true); edit("Version three", "Version four");
  // The old one ends before the new one starts, so for a moment nobody answers. That is not an answer yet.
  let four = false;
  for (const end = Date.now() + 30000; !four && Date.now() < end;) { four = await fetch(EDIT + "/").then(r => r.text()).then(t => t.includes("Version four"), () => false); if (!four) await sleep(100); }
  check("the next version is there", four);
  await sleep(300); check("a page that nobody looks at waits", await p.run("document.body.textContent.includes('Version three')"));
  await hide(false); check("until somebody does", await p.until("document.body?.textContent.includes('Version four')", 10000) !== false);
  return p;
}
function fine(part, logs) {
  // Only what was tried on purpose, like a script that is not ours, and the icon that Chrome asks for by itself.
  // Chrome also warns that our own map has the origin of the site. It has, and may do less for it.
  const odd = logs.filter(l => !/^An iframe which has both allow-scripts and allow-same-origin .*\/_op\/guest\/map\?|Content.Security.Policy|400 \(|ERR_|example\.com|\/favicon\.ico$/.test(l));
  check(`${part}: the browser has nothing to complain about`, !odd.length, odd);
}
try {
  // Without this, the first part would fail with an error that says nothing about Chrome.
  let there = false;
  for (const end = Date.now() + 60000; !there && Date.now() < end && chrome.exitCode === null;) try { there = (await fetch("http://127.0.0.1:19447/json/version")).ok; } catch { await sleep(50); }
  if (!there) throw new Error(`Chrome does not answer. It ended with ${chrome.exitCode}, and said: ${chromeSaid.slice(-2000)}`);
  // `sort sort sort` tries only that, so often. Moves that come quickly need luck to go wrong.
  // `Firefox sort` does it in only that one.
  const parts = { talk, sort, caged, pick, ready, themes, drawn, people, small, odd, left, edit_and_look }, asked = process.argv.slice(5), only = asked.filter(n => parts[n]);
  const browsers = ["Chrome", ...process.argv[4] === "firefox" ? ["Firefox"] : []].filter(b => asked.includes(b) || !["Chrome", "Firefox"].some(x => asked.includes(x)));
  for (const n of asked) if (!parts[n] && !browsers.includes(n)) throw new Error(`there is no part ${n}, or no such browser here`);
  if (browsers.includes("Firefox")) fox = await startFirefox();
  for (using of browsers) for (const name of only.length ? only : Object.keys(parts)) {
    doing = `in ${name}`; const p = await parts[name](); fine(name, p.logs); await p.close?.();
  }
  doing = "in offline"; if (!asked.length) await offline(browsers);
} catch (e) { check("the test itself", false, doing, e, e.gone && using === "Firefox" ? await fox.last() : ""); } finally { chrome.kill(); fox?.it.kill(); await sleep(300); }
console.log(`${all - bad} of ${all} checks in a browser passed`); process.exit(bad ? 1 : 0);
