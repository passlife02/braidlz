// Optional developer QA: real Chrome + CDP, no npm dependencies (Node 22+).
// Usage: node tools/verify_workbench.mjs [--port 9333]
// If you do not pass --port, this script launches a temporary headless Chrome.
// Screenshots are written to docs/screenshots/ only when --screenshots is passed.

import { spawn } from "node:child_process";
import { access, mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import process from "node:process";
import { fileURLToPath, pathToFileURL } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(__dirname, "..");
const pageUrl = pathToFileURL(path.join(root, "index.html")).href;
const args = process.argv.slice(2);
const flag = (name) => args.includes(name);
const option = (name, fallback = null) => {
  const position = args.indexOf(name);
  return position >= 0 && position + 1 < args.length ? args[position + 1] : fallback;
};
const explicitPort = option("--port");
const makeShots = flag("--screenshots");
const shotDir = path.join(root, "docs", "screenshots");
const ChromeCandidates = [
  process.env.CHROME_PATH,
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/usr/bin/google-chrome",
  "/usr/bin/chromium",
].filter(Boolean);

const sleep = (milliseconds) => new Promise((resolve) => setTimeout(resolve, milliseconds));
let ownedChrome = null;
let temporaryProfile = null;
let port = explicitPort ? Number(explicitPort) : 9333;

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) throw new Error(`${response.status} ${url}`);
  return response.json();
}

async function listening(onPort) {
  try {
    return await fetchJson(`http://127.0.0.1:${onPort}/json/version`);
  } catch {
    return null;
  }
}

if (!(await listening(port))) {
  const executable = (await Promise.all(ChromeCandidates.map(async (candidate) => {
    try { await access(candidate); return candidate; } catch { return null; }
  }))).find(Boolean);
  if (!executable) throw new Error("Chrome was not found. Set CHROME_PATH or pass --port to a running CDP endpoint.");
  temporaryProfile = await mkdtemp(path.join(tmpdir(), "braidlz-cdp-"));
  ownedChrome = spawn(executable, [
    "--headless=new", "--remote-debugging-port=" + port, "--user-data-dir=" + temporaryProfile,
    "--window-size=1440,1000", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
    "--disable-background-networking", "about:blank",
  ], { stdio: "ignore" });
  for (let attempt = 0; attempt < 80; attempt += 1) {
    if (await listening(port)) break;
    await sleep(150);
  }
  if (!(await listening(port))) throw new Error("Chrome did not open its debugging port.");
}

class CDP {
  constructor(webSocketUrl) {
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
    this.socket = new WebSocket(webSocketUrl);
  }
  async connect() {
    await new Promise((resolve, reject) => {
      this.socket.addEventListener("open", resolve, { once: true });
      this.socket.addEventListener("error", reject, { once: true });
    });
    this.socket.addEventListener("message", async (event) => {
      const message = JSON.parse(typeof event.data === "string" ? event.data : await event.data.text());
      if (message.id) {
        const pending = this.pending.get(message.id);
        if (!pending) return;
        this.pending.delete(message.id);
        if (message.error) pending.reject(new Error(`${pending.method}: ${message.error.message}`));
        else pending.resolve(message.result);
      } else if (message.method) {
        for (const listener of this.listeners.get(message.method) || []) listener(message.params);
      }
    });
  }
  on(method, listener) {
    if (!this.listeners.has(method)) this.listeners.set(method, []);
    this.listeners.get(method).push(listener);
  }
  once(method) {
    return new Promise((resolve) => {
      const listener = (params) => {
        this.listeners.set(method, (this.listeners.get(method) || []).filter((entry) => entry !== listener));
        resolve(params);
      };
      this.on(method, listener);
    });
  }
  send(method, params = {}) {
    const id = this.nextId;
    this.nextId += 1;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject, method });
      this.socket.send(JSON.stringify({ id, method, params }));
    });
  }
  close() { this.socket.close(); }
}

async function evaluate(cdp, expression) {
  const result = await cdp.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (result.exceptionDetails) {
    const detail = result.exceptionDetails.exception?.description || result.exceptionDetails.text;
    throw new Error("Page evaluation failed: " + detail + "\nExpression: " + expression.slice(0, 240));
  }
  return result.result.value;
}

const failures = [];
const notes = [];
function check(condition, message) {
  if (!condition) failures.push(message);
  else notes.push("ok  " + message);
}

const targets = await fetchJson(`http://127.0.0.1:${port}/json/list`);
const target = targets.find((entry) => entry.type === "page");
if (!target) throw new Error("No page target was found.");
const cdp = new CDP(target.webSocketDebuggerUrl);
await cdp.connect();

const exceptions = [];
const consoleErrors = [];
const network = [];
cdp.on("Runtime.exceptionThrown", (params) => exceptions.push(params.exceptionDetails.exception?.description || params.exceptionDetails.text));
cdp.on("Runtime.consoleAPICalled", (params) => {
  if (params.type === "error" || params.type === "assert") consoleErrors.push(params.args.map((arg) => arg.value ?? arg.description).join(" "));
});
cdp.on("Log.entryAdded", (params) => {
  if (params.entry.level === "error" && params.entry.source !== "network") consoleErrors.push(params.entry.text);
});
cdp.on("Network.requestWillBeSent", (params) => network.push(params.request.url));
await cdp.send("Page.enable");
await cdp.send("Runtime.enable");
await cdp.send("Log.enable");
await cdp.send("Network.enable");

async function setViewport(width, height, mobile, scale = 1) {
  await cdp.send("Emulation.setDeviceMetricsOverride", {
    width, height, deviceScaleFactor: scale, mobile, screenWidth: width, screenHeight: height,
  });
  await cdp.send("Emulation.setTouchEmulationEnabled", { enabled: mobile, maxTouchPoints: mobile ? 5 : 1 });
}

async function load(width, height, mobile = false, scale = 1) {
  await setViewport(width, height, mobile, scale);
  const loaded = cdp.once("Page.loadEventFired");
  await cdp.send("Page.navigate", { url: pageUrl });
  await loaded;
  for (let attempt = 0; attempt < 60; attempt += 1) {
    const ready = await evaluate(cdp, "document.readyState === 'complete' && document.querySelectorAll('.tok-card').length > 0");
    if (ready) break;
    await sleep(100);
  }
  await sleep(220);
}

async function screenshot(name, clip) {
  if (!makeShots) return;
  await mkdir(shotDir, { recursive: true });
  const params = { format: "png", fromSurface: true, captureBeyondViewport: Boolean(clip) };
  if (clip) params.clip = { ...clip, scale: 1 };
  const shot = await cdp.send("Page.captureScreenshot", params);
  await writeFile(path.join(shotDir, name), Buffer.from(shot.data, "base64"));
}

async function scrollTo(selector) {
  await evaluate(cdp, `document.querySelector(${JSON.stringify(selector)}).scrollIntoView({block:'start',behavior:'instant'})`);
  await sleep(180);
}

try {
  // ---------- Desktop ----------
  await load(1440, 1000);
  check(exceptions.length === 0 && consoleErrors.length === 0, "desktop load has no JS exceptions or console errors");
  const overview = await evaluate(cdp, `({
    in: document.querySelector('#metricIn').textContent,
    out: document.querySelector('#metricOut').textContent,
    saved: document.querySelector('#metricSaved').textContent,
    ratio: document.querySelector('#metricRatio').textContent,
    tabs: [...document.querySelectorAll('.spec-tab')].map(b => b.getAttribute('aria-selected')),
    label: document.querySelector('#specLabel').textContent,
    block: document.querySelector('#blockCounter').textContent,
    selected: document.querySelector('.tok.active')?.textContent,
    detailKind: document.querySelector('#detailKind').textContent,
    codeRows: document.querySelectorAll('.codebook-table tbody tr').length,
    candRows: document.querySelectorAll('.cand').length,
    ledgerRows: document.querySelectorAll('#ledgerBody tr').length,
    overflow: document.documentElement.scrollWidth - window.innerWidth
  })`);
  check(overview.in === "19,153" && overview.out === "12,754" && overview.saved === "6,399" && overview.ratio === "66.59%", "five-specimen totals match the real codec: 19,153 → 12,754 B");
  check(overview.tabs.join(",") === "true,false,false,false,false" && overview.label === "引擎源码", "first specimen tab is selected on load");
  check(/BLOCK 01 \/ 03/.test(overview.block), "source specimen opens on block 1 of 3");
  check(Boolean(overview.selected) && overview.detailKind === "LITERAL", "first visible byte token is active and anatomised");
  check(overview.codeRows >= 1 && overview.codeRows <= 12 && overview.candRows === 4 && overview.ledgerRows === 3, "codebook, four candidates, and three ledger rows are rendered");
  check(overview.overflow <= 0, "desktop page has no horizontal overflow");
  await screenshot("desktop-home.png");

  // Switch specimen and exercise match, playback, bit anatomy, codebook hit.
  await evaluate(cdp, `document.querySelector('.spec-tab[data-sample="0"]').click()`);
  await evaluate(cdp, `document.querySelector('.tok.match')?.click()`);
  await sleep(120);
  const match = await evaluate(cdp, `({
    kind: document.querySelector('#detailKind').textContent,
    title: document.querySelector('#detailName').textContent,
    fields: [...document.querySelectorAll('#bitFields .bf-bits')].map(n => n.textContent),
    copy: document.querySelector('#detailCopy').textContent,
    hits: document.querySelectorAll('.codebook-table tr.hit').length,
    active: document.querySelector('.tok.active')?.textContent,
    cardActive: document.querySelector('.tok-card.active')?.getAttribute('aria-pressed')
  })`);
  check(match.kind === "BACK-REFERENCE" && match.title === "回指复制" && match.fields.length >= 2, "clicking a match shows its back-reference anatomy");
  check(match.fields.every((bits) => /^[01]+$/.test(bits)) && match.copy.includes("已经解码"), "anatomy is made of real bit strings plus a plain-language explanation");
  check(match.cardActive === "true", "active token is mirrored in the token rail");
  await scrollTo("#lab");
  await screenshot("desktop-lab.png");

  // Playback at 2× should advance; pause should stop.
  const before = await evaluate(cdp, `Number(document.querySelector('#tokenCounter').textContent.match(/TOKEN (\\d+)/)[1])`);
  await evaluate(cdp, `document.querySelector('.speed button[data-speed="2"]').click(); document.querySelector('#playBtn').click()`);
  await sleep(760);
  const during = await evaluate(cdp, `({counter: document.querySelector('#tokenCounter').textContent, label: document.querySelector('#playBtn').textContent})`);
  await evaluate(cdp, `document.querySelector('#playBtn').click()`);
  await sleep(80);
  const afterPause = await evaluate(cdp, `({counter: document.querySelector('#tokenCounter').textContent, label: document.querySelector('#playBtn').textContent, pressed: document.querySelector('.speed button[data-speed="2"]').getAttribute('aria-pressed')})`);
  const duringNumber = Number(during.counter.match(/TOKEN (\d+)/)[1]);
  check(during.label.includes("暂停") && duringNumber !== before, "2× playback advances the current token and switches to pause");
  check(afterPause.label.includes("播放") && afterPause.pressed === "true", "pause restores the play button and keeps the selected speed");

  // Next block by header arrow; ledger mirrors it.
  await evaluate(cdp, `document.querySelector('#nextBlock').click()`);
  await sleep(150);
  const nextBlock = await evaluate(cdp, `({
    block: document.querySelector('#blockCounter').textContent,
    currentRow: document.querySelector('#ledgerBody tr.current')?.dataset.index,
    currentCard: document.querySelector('.ledger-card.current')?.dataset.index,
    prevDisabled: document.querySelector('#prevBlock').disabled
  })`);
  check(/BLOCK 02 \/ 03/.test(nextBlock.block) && nextBlock.currentRow === "1" && nextBlock.currentCard === "1" && !nextBlock.prevDisabled, "next-block control updates the trace and both ledger views");

  // Switch specimen to run banner, then inspect a run token.
  await evaluate(cdp, `document.querySelector('.spec-tab[data-sample="3"]').click()`);
  await sleep(150);
  const runBefore = await evaluate(cdp, `({method: document.querySelector('#detailMethod').textContent, rows: document.querySelectorAll('#ledgerBody tr').length, current: document.querySelector('#ledgerBody tr.current')?.dataset.index})`);
  await evaluate(cdp, `document.querySelector('.tok-card.run').click()`);
  await sleep(120);
  const run = await evaluate(cdp, `({
    kind: document.querySelector('#detailKind').textContent,
    title: document.querySelector('#detailName').textContent,
    fields: [...document.querySelectorAll('#bitFields .bf-bits')].map(n => n.textContent),
    labels: [...document.querySelectorAll('#bitFields .bf-label')].map(n => n.textContent),
    block: document.querySelector('#blockCounter').textContent
  })`);
  check(runBefore.method.startsWith("RLE") && runBefore.rows === 1 && runBefore.current === "0", "run-banner specimen selects RLE and resets the ledger to its first block");
  check(run.kind === "RUN" && run.title === "游程重复" && run.fields.length >= 2 && run.fields.every((bits) => /^[01]+$/.test(bits)) && /BLOCK 01 \/ 01/.test(run.block), "clicking a short run token shows its symbol-length and repeated-byte bits");
  const runShot = await evaluate(cdp, `(() => { const e=document.querySelector('.lab-top'); const r=e.getBoundingClientRect(); return {x:0,y:r.top+window.scrollY,width:1440,height:Math.min(1000, e.offsetHeight+50)}; })()`);
  await screenshot("desktop-run.png", runShot);
  // A longer run carries a third field: the extra length bits in the ladder.
  const longRun = await evaluate(cdp, `(async () => {
    for (const card of document.querySelectorAll('.tok-card.run')) {
      card.click();
      await new Promise(r => setTimeout(r, 15));
      const labels = [...document.querySelectorAll('#bitFields .bf-label')].map(n => n.textContent);
      const fields = [...document.querySelectorAll('#bitFields .bf-bits')].map(n => n.textContent);
      if (fields.length === 3) return {labels, fields, counter: document.querySelector('#tokenCounter').textContent};
    }
    return {labels: [], fields: [], counter: ''};
  })()`);
  check(longRun.fields.length === 3 && longRun.labels.some((label) => label.includes("余数")), "a longer run exposes a third field for its Huffman-coded length remainder");

  // Noise specimen: STORE path and empty codebook state.
  await evaluate(cdp, `document.querySelector('.spec-tab[data-sample="4"]').click()`);
  await sleep(180);
  const noise = await evaluate(cdp, `({
    kind: document.querySelector('#detailKind').textContent,
    title: document.querySelector('#detailName').textContent,
    codeEmpty: document.querySelector('.codebook-empty')?.textContent || '',
    winner: document.querySelector('#winnerChip').textContent,
    winnerRows: document.querySelectorAll('.cand.winner').length,
    winnerMethod: document.querySelector('.cand.winner .cand-key')?.textContent,
    cards: document.querySelectorAll('.tok-card').length,
    playDisabled: document.querySelector('#playBtn').disabled,
    storeField: Boolean(document.querySelector('.store-field')),
    ledgerRows: document.querySelectorAll('#ledgerBody tr').length
  })`);
  check(noise.kind === "VERBATIM" && noise.title === "原样封存" && noise.storeField && noise.codeEmpty.includes("STORE 不建码本"), "noise specimen shows VERBATIM anatomy with an explicit no-codebook state");
  check(noise.winner.includes("STORE") && noise.winnerRows === 1 && noise.winnerMethod === "STORE" && noise.cards === 1 && noise.playDisabled === true, "STORE wins the noise block, has one token card, and disables meaningless playback");
  check(noise.ledgerRows === 2, "noise specimen ledger lists both blocks");
  await screenshot("desktop-store.png", await evaluate(cdp, `(() => { const e=document.querySelector('.lab-top'); const r=e.getBoundingClientRect(); return {x:0,y:r.top+window.scrollY,width:1440,height:Math.min(1000, e.offsetHeight+50)}; })()`));

  // Ledger sorting, FLIP animation hook, aria-sort, and a row click.
  await evaluate(cdp, `document.querySelector('.spec-tab[data-sample="0"]').click()`);
  await sleep(150);
  await evaluate(cdp, `window.__flipCalls = 0; if (!window.__origAnimate) { window.__origAnimate = Element.prototype.animate; Element.prototype.animate = function(...a) { window.__flipCalls += 1; return window.__origAnimate.apply(this, a); }; }`);
  await evaluate(cdp, `document.querySelector('#ledgerTable button.srt[data-key="output_size"]').click()`);
  await sleep(80);
  const asc = await evaluate(cdp, `({
    sort: document.querySelector('#ledgerTable th[data-key="output_size"]').getAttribute('aria-sort'),
    values: [...document.querySelectorAll('#ledgerBody tr')].map(r => Number(r.querySelector('[data-metric="output_size"]').textContent.replace(/,/g,''))),
    flip: window.__flipCalls,
    firstIndex: document.querySelector('#ledgerBody tr').dataset.index
  })`);
  await sleep(330);
  await evaluate(cdp, `document.querySelector('#ledgerTable button.srt[data-key="output_size"]').click()`);
  await sleep(80);
  const desc = await evaluate(cdp, `({
    sort: document.querySelector('#ledgerTable th[data-key="output_size"]').getAttribute('aria-sort'),
    values: [...document.querySelectorAll('#ledgerBody tr')].map(r => Number(r.querySelector('[data-metric="output_size"]').textContent.replace(/,/g,''))),
    transform: getComputedStyle(document.querySelector('#ledgerTable th[data-key="output_size"] .arw')).transform,
    flip: window.__flipCalls,
    cards: [...document.querySelectorAll('.ledger-card')].map(c => Number(c.dataset.index))
  })`);
  check(asc.sort === "ascending" && asc.values.every((value, i, all) => i === 0 || all[i - 1] <= value), "clicking output header sorts ascending and sets aria-sort=ascending");
  check(asc.flip > 0, "row reorder calls the 300ms FLIP animation primitive");
  check(desc.sort === "descending" && desc.values.every((value, i, all) => i === 0 || all[i - 1] >= value) && desc.values.some((value, i, all) => i > 0 && value !== all[i - 1]), "second click sorts descending and at least one row actually moves");
  check(desc.transform !== "none", "descending arrow is rotated");
  const descOrder = await evaluate(cdp, `[...document.querySelectorAll('#ledgerBody tr')].map(r => Number(r.dataset.index))`);
  check(desc.cards.join(",") === descOrder.join(","), "mobile cards follow the same sorted block order");
  const targetBlock = descOrder.find((index) => index !== 0);
  await evaluate(cdp, `document.querySelector('#ledgerBody tr[data-index="${targetBlock}"]').click()`);
  await sleep(1100);
  const clicked = await evaluate(cdp, `({block: document.querySelector('#blockCounter').textContent, row: document.querySelector('#ledgerBody tr.current')?.dataset.index, scrollY: Math.round(window.scrollY), loomTop: Math.round(document.querySelector('.lab-top').getBoundingClientRect().top + window.scrollY)})`);
  check(clicked.row === String(targetBlock) && new RegExp("BLOCK 0" + (targetBlock + 1)).test(clicked.block), "clicking a sorted ledger row switches the active block");
  check(Math.abs(clicked.scrollY - clicked.loomTop) < 120, "ledger row click brings the loom back into view");
  await scrollTo("#ledger");
  await screenshot("desktop-ledger.png");

  // ---------- Mobile ----------
  await load(390, 844, true, 2);
  const mobile = await evaluate(cdp, `({
    innerWidth: window.innerWidth,
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    table: getComputedStyle(document.querySelector('#ledgerTable')).display,
    cards: getComputedStyle(document.querySelector('#ledgerCards')).display,
    sort: getComputedStyle(document.querySelector('.mobile-sort')).display,
    tabsOverflow: document.querySelector('#specimenTabs').scrollWidth > document.querySelector('#specimenTabs').clientWidth,
    ledgerCardCount: document.querySelectorAll('.ledger-card').length,
    heroTitle: document.querySelector('#hero-title').getBoundingClientRect().width,
    titleFont: getComputedStyle(document.querySelector('#hero-title')).fontSize
  })`);
  check(mobile.overflow <= 0 && mobile.innerWidth === 390, "390px mobile page has no horizontal overflow");
  check(mobile.table === "none" && mobile.cards === "flex" && mobile.sort === "flex", "mobile replaces the wide ledger table with a card list and sort controls");
  check(mobile.tabsOverflow && mobile.ledgerCardCount === 3, "mobile specimen tabs scroll horizontally and all ledger cards exist");
  await screenshot("mobile-home.png");
  await scrollTo("#lab");
  await screenshot("mobile-lab.png");
  await evaluate(cdp, `document.querySelector('.tok-card.match')?.click()`);
  await sleep(160);
  await scrollTo(".detail-panel");
  await screenshot("mobile-detail.png");
  // Mobile native sort controls: choose output bytes and toggle direction.
  await scrollTo("#ledger");
  await evaluate(cdp, `(() => { const s=document.querySelector('#mobileSort'); s.value='output_size'; s.dispatchEvent(new Event('change',{bubbles:true})); })()`);
  await sleep(100);
  const mSortUp = await evaluate(cdp, `({dir: document.querySelector('#mobileDir').textContent, values: [...document.querySelectorAll('.ledger-card')].map(c => c.dataset.index)})`);
  await evaluate(cdp, `document.querySelector('#mobileDir').click()`);
  await sleep(100);
  const mSortDown = await evaluate(cdp, `({dir: document.querySelector('#mobileDir').textContent, assert: document.querySelector('#ledgerTable th[data-key="output_size"]').getAttribute('aria-sort')})`);
  check(mSortUp.dir.includes("升序") && mSortDown.dir.includes("降序") && mSortDown.assert === "descending", "mobile sort select and direction toggle drive the same ledger state");
  await screenshot("mobile-ledger.png");

  // Network audit covers everything loaded before the mobile reload as well.
  const external = [...new Set(network)].filter((url) => !url.startsWith("file:") && !url.startsWith("data:") && !url.startsWith("blob:"));
  check(external.length === 0, "no external network requests (CDN, fonts, telemetry) were made");
  check(exceptions.length === 0, "no uncaught exceptions across all interactions and both viewports");
  check(consoleErrors.length === 0, "no console errors across all interactions and both viewports");

  if (makeShots) notes.push("screenshots → " + path.relative(root, shotDir));
  if (external.length) notes.push("external requests: " + external.join(", "));
  if (exceptions.length) notes.push("exceptions: " + exceptions.join(" | "));
  if (consoleErrors.length) notes.push("console errors: " + consoleErrors.join(" | "));
  console.log(notes.join("\n"));
  if (failures.length) {
    console.error("\nFAILED CHECKS (" + failures.length + "):\n" + failures.map((f) => " - " + f).join("\n"));
    process.exitCode = 1;
  } else {
    console.log(`\n全部通过：浏览器内验收 ${notes.length} 项。`);
  }
} finally {
  cdp.close();
  if (ownedChrome) ownedChrome.kill();
  if (temporaryProfile) {
    await sleep(250);
    await rm(temporaryProfile, { recursive: true, force: true }).catch(() => {});
  }
}
