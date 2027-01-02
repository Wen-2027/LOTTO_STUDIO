// The browser's half of remote.py (T-81, D-081): reads the ciphertext from GitHub and
// decrypts it here. The token goes to API alone; token and key are never part of a
// message to the server, a URL, a log line or an error text. What is kept: the token, a
// key that cannot be exported, the ciphertext. What is sent: the decrypted, signed bundle.
const API = "https://api.github.com";
const HEADER = "LSBUNDLE\x04", NONCE = 12, SIGNATURE = 64;
const RECHECK = 600e3;  // ciphertext this young is used without asking again (ms)
const KEEP = 24 * 3600e3;  // ... and this old while GitHub cannot be reached
const HOLD = 60e3;  // no request this soon after a failed one
const TIMEOUT = 60e3, RESEND = 30e3;
// GitHub's documented words for a token with too few rights ("Troubleshooting the REST API")
const NO_RIGHT = "Resource not accessible by personal access token";

class Stop extends Error {
  constructor(code) { super(code); this.code = code; }
}

function database() {
  return new Promise((done, fail) => {
    const open = indexedDB.open("lotto-remote", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("kv");
    open.onsuccess = () => done(open.result);
    open.onerror = open.onblocked = () => fail(new Stop("browser"));
  });
}

async function store(mode, work) {
  const db = await database();
  try {
    return await new Promise((done, fail) => {
      const change = db.transaction("kv", mode), request = work(change.objectStore("kv"));
      change.oncomplete = () => done(request?.result);
      change.onerror = change.onabort = () => fail(new Stop("browser"));
    });
  } finally { db.close(); }
}
const get = name => store("readonly", kv => kv.get(name));
const drop = name => store("readwrite", kv => { kv.delete(name); });
// only while the device is set up: a read that ends after a logout leaves nothing behind
const keep = (name, value) => store("readwrite", kv => {
  kv.getKey("auth").onsuccess = event => { if (event.target.result) kv.put(value, name); };
});

function messageOf(text) {
  try { return JSON.parse(text).message; } catch { return ""; }
}

async function ask(path, token, {etag, probe} = {}) {
  const headers = {Authorization: `Bearer ${token}`, Accept: "application/vnd.github.raw+json"};
  if (etag) headers["If-None-Match"] = etag;
  if (probe) headers["Content-Type"] = "application/json";
  let answer, text = "";
  try {
    answer = await fetch(API + path, {
      method: probe ? "POST" : "GET", body: probe, headers, redirect: "manual", cache: "no-store",
      credentials: "omit", referrerPolicy: "no-referrer", signal: AbortSignal.timeout(TIMEOUT)});
    if (answer.status === 200)
      return {code: "ok", etag: answer.headers.get("ETag") || "",
              blob: new Uint8Array(await answer.arrayBuffer())};
    if (answer.status === 403) text = await answer.text();
  } catch { return {code: "down"}; }
  const status = answer.status, limited = status === 403 && (
    answer.headers.get("x-ratelimit-remaining") === "0" || /rate limit/i.test(text));
  if (answer.type === "opaqueredirect") return {code: "redirect"};
  if (status === 429 || status >= 500 || limited) return {code: "down"};
  if (probe) {  // a limit, too, is a 403: only what says "no right to" counts as that
    if (status === 201 || status === 422) return {code: "writes"};
    return {code: status === 404 || (status === 403 && messageOf(text) === NO_RIGHT)
      ? "reads" : "unclear"};
  }
  return {code: {304: "same", 401: "token", 403: "denied", 404: "missing"}[status] || "odd"};
}

async function decrypt(blob, key) {
  const head = blob.subarray(0, HEADER.length), start = HEADER.length + NONCE;
  if (String.fromCharCode(...head) !== HEADER) throw new Stop("version");
  try {
    return new Uint8Array(await crypto.subtle.decrypt(
      {name: "AES-GCM", iv: blob.subarray(HEADER.length, start), additionalData: head},
      key, blob.subarray(start)));
  } catch { throw new Stop("key"); }
}

function base64(bytes) {
  let text = "";
  for (let i = 0; i < bytes.length; i += 32768)
    text += String.fromCharCode(...bytes.subarray(i, i + 32768));
  return btoa(text);
}
const hex = bytes => Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
function createdAt(plain) {
  const size = new DataView(plain.buffer).getUint32(SIGNATURE), start = SIGNATURE + 4;
  return JSON.parse(new TextDecoder().decode(plain.subarray(start, start + size))).created_at;
}

let page = null;  // what the last run of the script handed over
let busy = false, again = false, epoch = 0, timer = 0;
let failed = {code: "", at: 0}, sent = {id: "", at: 0}, reread = "";
let stopped = "";  // after a logout, how it went: nothing is read or sent until a new set-up
const LOGOUTS = ["logout", "kept", "unmarked"];
// T-35: what is known of the kept set-up, one line each. The database's write, a read over a new
// connection, the browser's answer about persistent storage and the log-out mark are separate
// facts: a refused or unknown persistence is no failed save.
let report = null;  // of a save on this page: {back: read over a new connection, persisted}
const PERSIST = {true: "已准。", undefined: "查詢中。", null: "未知（瀏覽器沒有回報）。",
  false: "未准（不影響保存結果；瀏覽器仍可能在空間不足時清除網站資料）。"};
const others = "BroadcastChannel" in globalThis ? new BroadcastChannel("lotto-remote") : null;

const find = id => page.parentElement.querySelector(id);
const write = (id, text) => {  // only a change, or a screen reader says it every minute
  if (find(id).textContent !== text) find(id).textContent = text;
};
const tell = text => write("#saved", text);  // of a save; the state does not wipe it out
function say(text, state, step = "") {
  const box = find("#box");
  write("#status", text);
  write("#next", step && `下一步：${step}`);
  if (box.dataset.state === state) return;
  box.dataset.state = state;
  // in good order one line is enough, except right after a save
  find("#ready").open = state === "bad" || Boolean(report);
}
const send = message => page.setTriggerValue("message", message);

// true, false, or null where the browser does not say; "persist" asks it not to evict the data
async function persistence(method) {
  try {
    const answer = await navigator.storage?.[method]?.();
    return typeof answer === "boolean" ? answer : null;
  } catch { return null; }
}
function facts(wrote = "", back = "", persisted = "", mark = "") {
  write("#wrote", wrote && `寫入：${wrote}`);
  write("#readback", back && `讀回：${back}`);
  write("#persisted", persisted && `持久儲存：${persisted}`);
  write("#mark", mark && `登出標記：${mark}`);
}
async function describe() {  // only where the set-up was just found: so no log-out mark
  const mine = epoch, now = report ? report.persisted : await persistence("persisted");
  if (mine !== epoch) return;
  facts(report && "瀏覽器回報完成。",
    !report ? "本次讀到先前保存的設定。" : report.back ? "保存後另開連線讀到設定。"
      : "保存後另開連線沒有讀到，尚未確認；請重新整理頁面查看。",
    PERSIST[now], "無。");
}

function gone(code) {
  const [title, step] = page.data.next[code], fresh = code === "setup" || code === "logout";
  say(title, fresh ? "setup" : "bad", step);
  find("#setup").hidden = !fresh
    && !["token", "denied", "missing", "key", "kept", "unmarked"].includes(code);
  if (LOGOUTS.includes(code)) find("#ready").hidden = fresh;  // not cleared: log out again
  if (fresh) find("#unproven").hidden = true;
  if (code === "setup" || LOGOUTS.includes(code))
    facts("", "", "", {kept: "已記下，重新整理後不會自動載入。",
      unmarked: "未能記下。"}[code]);
  if (page.data.held || page.data.gone !== code) send({gone: code});
}

async function read(force) {
  const mine = epoch, path = `/repos/${page.data.repo}/contents/${page.data.file}?ref=main`;
  if (await get("out")) throw new Stop("kept");
  const auth = await get("auth");
  if (mine !== epoch) return;
  find("#ready").hidden = !auth;
  find("#unproven").hidden = !auth?.unproven;
  if (!auth) throw new Stop("setup");
  describe();
  if (page.data.floor > (await get("floor") || "")) await keep("floor", page.data.floor);
  let cache = await get("cache"), late = 0;
  const now = Date.now(), age = cache ? now - cache.at : NaN;  // a clock set back: negative
  // the server knows a newer one than this copy: ask GitHub at once, but once per copy
  const stale = page.data.stale && cache?.id === page.data.seen && cache.id !== reread;
  if (force || stale || !(age >= 0 && age < RECHECK)) {
    const wait = !force && failed.code && now >= failed.at && now - failed.at < HOLD;
    if (stale && !wait) reread = cache.id;
    const answer = wait ? failed : await ask(path, auth.token, {etag: cache?.etag});
    if (mine !== epoch) return;
    if (answer.code === "ok") cache = {etag: answer.etag, blob: answer.blob, at: now, id: ""};
    else if (answer.code === "same" && cache) cache.at = now;
    else {
      if (!wait) failed = {code: answer.code, at: now};
      if (answer.code !== "down" || !(age >= 0 && age < KEEP)) {
        await drop("cache");  // withdrawn: only a new answer shows data again
        throw new Stop(answer.code === "same" ? "odd" : answer.code);
      }
      late = Math.max(1, Math.round(age / 60e3));
    }
    if (!late) { failed = {code: "", at: 0}; await keep("cache", cache); }
  }
  if (mine !== epoch) return;
  find("#setup").hidden = true;
  if (force || !cache.id || cache.id !== page.data.seen) {
    if (cache.blob.length > page.data.max) throw new Stop("odd");
    let plain;
    try {
      plain = await decrypt(cache.blob, auth.key);
      if (createdAt(plain) < (await get("floor") || "")) throw new Stop("old");
    } catch (error) { await drop("cache"); throw error; }
    cache.id = hex(plain.subarray(0, SIGNATURE));
    await keep("cache", cache);
    if (mine !== epoch) return;
    if (!force && sent.id === cache.id && Date.now() - sent.at < RESEND) return;
    sent = {id: cache.id, at: Date.now()};
    setTimeout(() => sync(), RESEND + 1e3);  // in case the message was lost
    say("已解密，等待伺服器驗證簽章。", "wait");
    send({plain: base64(plain), late});
  } else {
    if (!page.data.held) say(page.data.refused[0], "bad", page.data.refused[1]);
    else if (late) say(`連不上 GitHub，沿用 ${late} 分鐘前確認的資料。`, "late");
    else say("已載入。", "ok");
    if (page.data.held && Boolean(late) !== page.data.late) send({late});
  }
}

async function sync(force = false) {
  if (stopped) return gone(stopped);
  if (busy) { again = true; return; }
  busy = true;
  const mine = epoch;
  try { await read(force); } catch (error) {
    if (mine === epoch) gone(error instanceof Stop ? error.code : "browser");
  } finally {
    busy = false;
    if (again) { again = false; sync(); }
  }
}

async function save() {
  const [tokenBox, keyBox] = [find("#token"), find("#key")];
  const token = tokenBox.value.trim(), text = keyBox.value.trim();
  tokenBox.value = keyBox.value = "";
  const {repo, file, texts} = page.data, mine = ++epoch;
  if (!/^github_pat_\w{20,244}$/.test(token))
    return tell("未保存：這不是 fine-grained 權杖（應以 github_pat_ 開頭）。");
  let raw;
  try { raw = Uint8Array.from(atob(text), c => c.charCodeAt(0)); } catch { raw = []; }
  if (raw.length !== 32) return tell("未保存：金鑰格式不符。請複製 NAS 上的整把金鑰，再貼一次權杖與金鑰。");
  find("#save").disabled = true;
  try {
    const key = await crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["decrypt"]);
    raw.fill(0);
    tell("檢查權杖與金鑰…");
    const answer = await ask(`/repos/${repo}/contents/${file}?ref=main`, token);
    if (answer.code !== "ok") throw new Stop(answer.code);
    // A write that can never succeed: no object has this id. A read-only token is turned
    // away before that is looked at. Not found is a refusal as well: the GET just worked.
    // Only proof that the token can write stops here (D-082); without an answer either way
    // it is kept, and the page says so for as long as it is.
    const probe = await ask(`/repos/${repo}/git/refs`, token, {
      probe: JSON.stringify({ref: "refs/heads/permission-check", sha: "0".repeat(40)})});
    if (probe.code === "writes")
      return tell("未保存：這把權杖可以寫入。它已進過瀏覽器頁面，建議到 GitHub 撤銷並更換"
        + "（NAS 若在使用，也要換成新的），再到這裡貼唯讀權杖。");
    await decrypt(answer.blob, key);
    if (mine !== epoch) return;
    await store("readwrite", kv => {
      kv.put({token, key, unproven: probe.code !== "reads"}, "auth");
      kv.put({etag: answer.etag, blob: answer.blob, at: Date.now(), id: ""}, "cache");
      kv.delete("out");
    });
    if (mine !== epoch) return;
    stopped = "";
    failed = {code: "", at: 0};
    tell("");
    let back = false;  // the write is done either way: a failed read only leaves it unconfirmed
    try { back = await store("readonly", kv => kv.getKey("auth")) === "auth"; } catch {}
    if (mine !== epoch) return;
    const saved = report = {back, persisted: undefined};  // not answered yet
    persistence("persist").then(answer => {  // not awaited: a browser may ask the user first
      saved.persisted = answer;
      if (report === saved) describe();
    });
    sync();
  } catch (error) {
    const code = error instanceof Stop ? error.code : "browser";
    tell(`未保存：${texts[code]}${code === "down" ? page.data.saveDown : page.data.next[code][1]}`);
  } finally {
    find("#save").disabled = false;
    if (mine !== epoch) tell("");  // logged out meanwhile: nothing was kept
  }
}

async function logout() {
  epoch += 1;
  stopped = "logout";
  report = null;
  send({gone: "logout"});  // first: the server forgets even if the browser cannot
  sent = {id: "", at: 0};
  let code = "logout", marked = true;
  // The mark comes first: should the clearing fail, it still stops the next page load.
  try { await store("readwrite", kv => { kv.put(true, "out"); }); } catch { marked = false; }
  try { await store("readwrite", kv => { kv.clear(); }); } catch {
    code = marked ? "kept" : "unmarked";
  }
  stopped = code;
  gone(code);
  others?.postMessage(code);  // last: another tab must not find the token still there
}
if (others) others.onmessage = event => {
  epoch += 1;
  report = null;
  stopped = LOGOUTS.includes(event.data) ? event.data : "logout";
  if (page) gone(stopped);
};
const wake = () => { if (page && !document.hidden) sync(); };

export default function (component) {
  if (!page && LOGOUTS.includes(component.data.gone)) stopped = component.data.gone;
  page = component;
  if (page.data.seen && page.data.seen === sent.id) sent = {id: "", at: 0};
  find("#save").onclick = save;
  find("#again").onclick = () => sync(true);
  find("#out").onclick = logout;
  if (!timer) {
    timer = setInterval(() => sync(), 60e3);
    document.addEventListener("visibilitychange", wake);
  }
  sync();
  return () => {
    clearInterval(timer);
    timer = 0;
    document.removeEventListener("visibilitychange", wake);
  };
}
