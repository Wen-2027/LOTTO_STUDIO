// Temporary WebAuthn PRF feasibility probe (passkey_probe.py; removable as a whole). It uses
// its own throw-away test passkey and no product secret or data. Everything stays in this
// page: nothing is stored or sent anywhere, and no PRF value or credential id is shown.
const NAME = "LOTTO 探測（可刪）";
const USER = "lotto-studio/probe/v1"; // fixed: a new test passkey replaces the old one
const SALT_A = "lotto-studio/passkey-probe/salt-a/v1"; // public, fixed, for the probe only
const SALT_B = "lotto-studio/passkey-probe/salt-b/v1";
const CODE = "lotto-studio/passkey-probe/code/v1";
const MANUAL = `請到密碼管理器刪除名為「${NAME}」的通行密鑰（其他裝置同步到的也一併確認）。`;
const ERRORS = {
  NotAllowedError: "已取消、逾時，或找不到可用的通行密鑰",
  SecurityError: "這個網址或視窗不允許使用通行密鑰",
  NotSupportedError: "此裝置不支援所需的通行密鑰類型",
};

const bytes = text => new TextEncoder().encode(text);
const random = () => crypto.getRandomValues(new Uint8Array(32));
const yes = value => value === true ? "是" : value === false ? "否" : "未回報";
const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);

const env = {};
let test = fresh(), other = null, message = "", busy = false, root = null;

// id: the test credential's id; a: digests under SALT_A, one per ceremony; b: under SALT_B
function fresh() {
  return {id: null, made: null, a: [], b: null, none: false};
}

// The PRF value is hashed at once and wiped; only the digest is held, for comparing.
async function digest(value) {
  const prf = new Uint8Array(value), domain = bytes(CODE);
  const input = new Uint8Array(domain.length + prf.length);
  input.set(domain);
  input.set(prf, domain.length);
  const out = new Uint8Array(await crypto.subtle.digest("SHA-256", input));
  prf.fill(0);
  input.fill(0);
  return out;
}

const code = d => String(new DataView(d.buffer).getUint32(0) % 10000).padStart(4, "0");

function flags(data) { // authenticator data, byte 32: user verified, backup eligible, backed up
  if (!data) return {};
  const f = new Uint8Array(data)[32];
  return {uv: !!(f & 4), be: !!(f & 8), bs: !!(f & 16)};
}

async function environment() {
  const pkc = window.PublicKeyCredential;
  env.host = location.hostname;
  env.agent = navigator.userAgent;
  env.secure = window.isSecureContext;
  env.api = !!(pkc && navigator.credentials);
  env.signal = !!pkc?.signalUnknownCredential;
  env.frame = "最上層視窗";
  if (window.top !== window) {
    env.frame = "在 iframe 內（跨來源）";
    try {
      if (window.top.location.origin === location.origin) env.frame = "在 iframe 內（與外層同源）";
    } catch {} // a cross-origin parent may not be read
  }
  const policy = document.featurePolicy;
  env.create = policy?.allowsFeature("publickey-credentials-create");
  env.get = policy?.allowsFeature("publickey-credentials-get");
  try { env.uvpaa = await pkc.isUserVerifyingPlatformAuthenticatorAvailable(); } catch {}
  try { env.prf = (await pkc.getClientCapabilities())["extension:prf"]; } catch {}
}

async function create() {
  test = fresh();
  other = null;
  const credential = await navigator.credentials.create({publicKey: {
    rp: {id: location.hostname, name: "LOTTO 探測"},
    user: {id: bytes(USER), name: NAME, displayName: NAME},
    challenge: random(),
    pubKeyCredParams: [{type: "public-key", alg: -7}, {type: "public-key", alg: -257}],
    authenticatorSelection: {residentKey: "required", requireResidentKey: true,
      userVerification: "required"},
    attestation: "none",
    timeout: 120000,
    extensions: {prf: {eval: {first: bytes(SALT_A)}}},
  }});
  const prf = credential.getClientExtensionResults().prf;
  test.id = new Uint8Array(credential.rawId);
  test.made = {enabled: prf?.enabled, result: !!prf?.results?.first,
    where: credential.authenticatorAttachment,
    ...flags(credential.response.getAuthenticatorData?.())};
  if (prf?.results?.first) test.a.push(await digest(prf.results.first));
  message = "已建立測試通行密鑰。請按第 2 步。";
}

function ask(allowCredentials, salts) {
  return navigator.credentials.get({publicKey: {
    rpId: location.hostname,
    challenge: random(),
    allowCredentials,
    userVerification: "required",
    timeout: 120000,
    extensions: {prf: {eval: salts}},
  }});
}

async function check() {
  const credential = await ask([{type: "public-key", id: test.id}],
    {first: bytes(SALT_A), second: bytes(SALT_B)});
  const results = credential.getClientExtensionResults().prf?.results;
  Object.assign(test.made, flags(credential.response.authenticatorData));
  test.none = !results?.first;
  if (test.none) {
    message = "驗證完成，但沒有回傳 PRF 結果。";
    return;
  }
  test.a.push(await digest(results.first));
  if (results.second) test.b = await digest(results.second);
  message = test.a.length < 2 ? "取得第 1 次結果。請再按一次第 2 步。" : "比對完成。";
}

// For a second device, or after a reload: no allow list, so the passkey must be discoverable.
async function compare() {
  other = null;
  const credential = await ask([], {first: bytes(SALT_A)});
  const results = credential.getClientExtensionResults().prf?.results;
  const handle = credential.response.userHandle;
  if (!handle || !same(new Uint8Array(handle), bytes(USER))) {
    message = "選到的不是本探測建立的通行密鑰，已忽略。";
    return;
  }
  test.id = new Uint8Array(credential.rawId);
  other = {code: results?.first ? code(await digest(results.first)) : null,
    where: credential.authenticatorAttachment,
    ...flags(credential.response.authenticatorData)};
  message = other.code ? "比對完成。請核對兩台裝置的比對碼。" : "此裝置沒有回傳 PRF 結果。";
}

async function clean() {
  if (!test.id || !env.signal) {
    message = `此頁無法自動清除。${MANUAL}`;
    return;
  }
  const credentialId = btoa(String.fromCharCode(...test.id))
    .replaceAll("+", "-").replaceAll("/", "_").replaceAll("=", "");
  await PublicKeyCredential.signalUnknownCredential({rpId: location.hostname, credentialId});
  test.id = null;
  message = `已通知密碼管理器移除，但本頁無法確認是否已刪除。${MANUAL}`;
}

async function run(step) {
  if (busy) return;
  busy = true;
  message = "進行中…";
  paint();
  try {
    await step();
  } catch (error) { // the name only; a cancelled ceremony says nothing about support
    message = `沒有完成：${ERRORS[error.name] || "發生錯誤"}（${error.name}）。`;
  }
  busy = false;
  paint();
}

function verdict() {
  if (env.api === false) return "不支援：此瀏覽器或視窗沒有通行密鑰功能";
  if (test.a.length >= 2) {
    return same(test.a[0], test.a[1]) ? "本裝置支援：同一密鑰兩次 PRF 結果一致"
      : "異常：兩次 PRF 結果不一致";
  }
  if (test.none) return "不支援：驗證成功但沒有 PRF 結果";
  if (other) return other.code ? "本裝置可取得 PRF：請核對比對碼" : "不支援：沒有 PRF 結果";
  return "尚未完成";
}

const where = a => a === "platform" ? "本機" : a === "cross-platform" ? "另一台裝置或安全金鑰" : "未回報";

function record() {
  const rows = [
    ["rpId（目前網址主機）", env.host],
    ["視窗位置", env.frame],
    ["安全連線（HTTPS 或本機）", yes(env.secure)],
    ["外框允許建立／驗證", `${yes(env.create)}／${yes(env.get)}`],
    ["瀏覽器有通行密鑰功能", yes(env.api)],
    ["可用裝置 PIN／螢幕鎖驗證", yes(env.uvpaa)],
    ["瀏覽器自報支援 PRF", yes(env.prf)],
    ["可自動清除（signalUnknownCredential）", yes(env.signal)],
    ["瀏覽器", env.agent],
  ];
  const made = test.made;
  if (made) {
    rows.push(["建立時回報 prf.enabled", yes(made.enabled)],
      ["建立時就有 PRF 結果", yes(made.result)],
      ["密鑰位置", where(made.where)],
      ["已驗證使用者（PIN／螢幕鎖等）", yes(made.uv)],
      ["密鑰可同步／已同步備份", `${yes(made.be)}／${yes(made.bs)}`],
      ["同一鹽兩次一致", test.a.length >= 2 ? yes(same(test.a[0], test.a[1])) : "尚未比對"],
      ["不同鹽結果不同", test.b && test.a.length ? yes(!same(test.a[0], test.b)) : "尚未取得"]);
    if (test.a.length) rows.push(["建立端比對碼", code(test.a[0])]);
  }
  if (other) {
    rows.push(["本次比對碼", other.code || "未取得"], ["比對用的密鑰位置", where(other.where)],
      ["比對：已驗證使用者", yes(other.uv)],
      ["比對：可同步／已同步備份", `${yes(other.be)}／${yes(other.bs)}`]);
  }
  return rows;
}

function paint() {
  const find = id => root.querySelector(id);
  const off = busy || !env.api;
  find("#create").disabled = off;
  find("#check").disabled = off || !test.made || !test.id;
  find("#compare").disabled = off;
  find("#clean").disabled = busy;
  find("#message").textContent = message;
  find("#verdict").textContent = verdict();
  find("#record").replaceChildren(...record().map(([name, value]) => {
    const item = document.createElement("li");
    item.textContent = `${name}：${value ?? "讀取中"}`;
    return item;
  }));
}

export default function (component) {
  root = component.parentElement;
  const on = (id, step) => root.querySelector(id).onclick = () => run(step);
  on("#create", create);
  on("#check", check);
  on("#compare", compare);
  on("#clean", clean);
  paint();
  environment().then(paint);
}
