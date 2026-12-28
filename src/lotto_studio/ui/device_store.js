// 本機保存（T-86）：只讀寫下面這一個 localStorage 鍵，不碰遠端資料元件的資料庫。
// 存什麼、還原時信什麼，全由 device_store.py 決定；這裡只搬文字。
const KEY = "lotto-studio/device-save";
let last = null;    // 本頁上次讀到或寫過的文字：沒變就不重寫，舊分頁的重跑也不蓋掉別頁
let there = false;  // 本頁確認過那一份存在：之後不見了＝在別處清除，不寫回去

export default function ({data, setTriggerValue}) {
  const send = message => setTriggerValue("message", message);
  try {
    if (data.op === "read") {
      const value = localStorage.getItem(KEY);
      const saving = last !== null;  // 本頁先前就在保存：伺服器換了工作階段（T-116）
      last = value;
      there = value !== null;
      send(there && value.length > data.max ? {big: true} : {value, saving});
    } else if (data.op === "write") {
      if (there && localStorage.getItem(KEY) === null) {
        last = null;
        there = false;
        send({removed: true});
      } else if (data.value !== last) {
        last = data.value;  // 失敗也記下：同一份內容只回報一次，不會重跑不停
        localStorage.setItem(KEY, data.value);
        there = true;
      }
    } else if (data.op === "confirm") {
      send({applied: true});  // 本元件掛在頁面最後：收到時，前面的元件都已畫上還原值
    } else {
      if (data.op === "clear") localStorage.removeItem(KEY);
      last = null;
      there = false;
    }
  } catch {
    send(data.op === "write" ? {failed: true} : {unavailable: true});
  }
}
