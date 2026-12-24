# CHECKPOINT｜唯一交接入口

更新：2026-12-24 UTC。階段：**M1 內部 Beta＋M2 資料**（[BLUEPRINT](BLUEPRINT.md)；[D-041](DECISION_LOG.md)：不公開部署）。部署 0。下一交付：內部 Beta 實測（T-66）、NAS 部署包（T-67）、真實資料統計驗收。

## 基準
[SPEC](SPEC.md) v1.3 施工基準。`main`＝7667446。最新 SHA 以 git 為準。

## 資料現況
工程容器不保存真實開獎資料（D-044 乙）；匯入與驗收在 Owner 私人電腦或 NAS 執行。Owner 2026-12-24 曾附 20 個年度 ZIP（96～115）：衍生檔與容器副本已刪除，**20 個上傳原檔為平台唯讀、刪不掉**，Owner 決定先留著、工程端不讀取（[刪除紀錄與雜湊](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8034859853)）。授權未完全核實（D-031）。

下表為刪除前以 16 檔（缺 101～103、105）算得之彙總，僅作歷史紀錄，未經獨立驗證，須在 Owner 端以 20 檔重驗（T-70、T-38）。

| 彩種 | 期數 | 最早～最新 | 最新連續區段 |
|---|---|---|---|
| 大樂透 | 1,760 | 2007-01-02～2026-11-27 | 106～115，1,129 期 |
| 威力彩 | 1,551 | 2008-01-24～2026-11-30 | 115，96 期（113～116 日程未核實，T-37） |

當時年內缺期 0、衝突 0，狀態 STALE：年度檔推定無法滿足 D-035 的 4 小時更新（單一快照，未核實）。下載主機 `robots.txt` 仍 503（12:51）。

## 任務池（唯一）
任務 T-01～T-72 共 72 號（T-05 併入、T-49 依 D-043 取消，有效 70）：DONE 37、LEASED 3、REVIEW 4、READY 0、WAIT 14、BLOCKED 12。

| ID | M | P | 任務 | 角色 | 狀態 | 依賴／解除條件 | 可寫範圍 | 驗收／證據 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-08 | M0 | P1 | L-A00 驗收 SPEC 八項與治理文件；Owner 確認 CONSTITUTION | L-A00、Owner | BLOCKED | 解除：簽核留言；證據包 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37) | Issue | 簽核留言 |
| T-02 | M0 | P4 | L-A00 GitHub 雙向通訊核證 | L-A00 | BLOCKED | 解除：L-A00 以 GitHub 回覆；現由 Owner 轉達 | Issue | 回覆含讀到的 SHA |
| T-29 | M7 | P1 | 建立 Streamlit 正式 APP（步驟 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37)） | Owner | WAIT | T-60（發布版本進 `main` 後才通知 Owner） | Streamlit 帳號 | 公開網址 |
| T-35 | M7 | P0 | 正式發布雲端實測：兩彩種選號、360px、手機、記憶體、冷啟動；通過才算正式交付 | L-A04、L-A08 | WAIT | T-29 | Issue | 實測紀錄與截圖 |
| T-10 | M2 | P0 | 歷史資料取得（[#9](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9)，D-027、D-031） | L-A02 | BLOCKED | 解除：Owner 端自存缺年度（101～103、105）並本機匯入；自動取得仍因 `robots.txt` 503 受阻 | `data/`、`scripts/` | 年度、筆數、授權依據、缺期；L-A07 |
| T-38 | M2 | P0 | 首批真實資料解析、欄位對應、健康報告 | L-A02 | BLOCKED | 解除：Owner 電腦或 NAS 以 T-70 指令回報彙總（D-044） | `data/` | G-DATA（SPEC 8.3）；L-A07 |
| T-68 | M2 | P0 | Owner 手動事項（清單 [#56](https://github.com/Wen-2027/LOTTO_STUDIO/issues/56)） | Owner | BLOCKED | 解除：Owner 自存缺年度（不上傳）、本機執行 T-70；獎級規則與開獎時間原文 | 私人資料目錄 | 交付紀錄含 SHA-256 |
| T-70 | M2 | P0 | 本機匯入與驗收一次性指令（只輸出彙總，D-044；[#54](https://github.com/Wen-2027/LOTTO_STUDIO/issues/54)） | L-A02 | LEASED | 施工中 | `data/`、`scripts/` | 虛構 ZIP 測試；輸出無逐期資料；L-A07 |
| T-71 | M1 | P1 | 低 CPU 下精修逾時可能回傳無益放寬（[#60](https://github.com/Wen-2027/LOTTO_STUDIO/issues/60)） | L-A05 | WAIT | T-64 併入（同改 `engine/`） | `engine/` | 低 CPU 重現或證偽；L-A07 |
| T-72 | M2 | P0 | 國庫署官方 Open API 研究（L-A00 優先；[#63](https://github.com/Wen-2027/LOTTO_STUDIO/issues/63)） | L-A02 | LEASED | 施工中 | Issue | 實際連線證據；L-A07 |
| T-43 | M2 | P1 | 官方資料使用、第三方雲端處理及再散布書面依據（T-69 A） | Owner、L-A00 | BLOCKED | 解除：寄出詢問稿 v2（[#56](https://github.com/Wen-2027/LOTTO_STUDIO/issues/56)）與裁示 | Issue | 書面回覆 |
| T-37 | M2 | P2 | 威力彩 113～116 年開獎日程官方出處 | L-A02 | BLOCKED | 解除：取得官方公告；未取得前威力彩歷史條件僅能用 96 期（S13 暫停） | `data/schedule.py` | 出處與測試 |
| T-41 | M2 | P2 | 私人永久儲存部署（建議 NAS） | L-A02、Owner | BLOCKED | 解除：L-A00 允許上機、Owner 提供 NAS 型號、DSM、Container Manager、空間、STOCK_FUND 時段、USB | 部署腳本 | 不開入站埠、隔離 STOCK_FUND |
| T-42 | M2 | P3 | 備份 3-2-1 與還原演練 | L-A02 | WAIT | T-41 | 部署腳本 | 一次成功還原紀錄 |
| T-44 | M2 | P4 | 第二合法來源交叉核對（Q11） | L-A02 | WAIT | 出現第二個已確認權利的來源 | `data/` | 衝突隔離測試 |
| T-46 | M3 | P2 | 統計頁：主號分布、特別號／第二區面板、樣本與截止期（[#59](https://github.com/Wen-2027/LOTTO_STUDIO/issues/59)） | L-A06 | REVIEW | 本批稽核；真實資料、瀏覽器版面未驗 | `ui/` | UI_UX；L-A07 |
| T-47 | M3 | P2 | 以真實資料驗收統計與均勻性檢定 | L-A03 | WAIT | T-38、T-46、T-70；Owner 端執行（D-044） | `tests/` | 結果與資料雜湊紀錄 |
| T-48 | M4 | P2 | S06、S07、S13 啟用；真實歷史可行性與預設值 | L-A05 | WAIT | T-38、T-45、T-70；Owner 端執行 | `engine/`、`ui/` | SPEC 1.4 重測；L-A07 |
| T-50 | M7 | P3 | 雲端引擎耗時與併發容量（正式發布驗收） | L-A05 | WAIT | T-29 | `engine/` | 雲端量測 |
| T-51 | M5 | P2 | 回測頁：設定、期間、結果、隨機基準（[#59](https://github.com/Wen-2027/LOTTO_STUDIO/issues/59)） | L-A06 | REVIEW | 本批稽核；真實資料、瀏覽器版面未驗 | `ui/` | SPEC 6.3；L-A07 |
| T-52 | M5 | P2 | 113 年起獎級規則原文與版本化 | L-A08 | BLOCKED | 解除：Owner 手動下載規則原文（來源禁自動取得） | `domain/prizes.py` | 官方出處；L-A07 |
| T-53 | M5 | P2 | 真實走步回測與報告 | L-A03 | WAIT | T-38、T-51、T-70；Owner 端執行 | 報告 | 重現與洩漏測試 |
| T-54 | M5 | P3 | 依歷史期別批次對獎（[#59](https://github.com/Wen-2027/LOTTO_STUDIO/issues/59)） | L-A06 | LEASED | 施工中 | `ui/` | 無資料時尚未啟用；L-A07 |
| T-56 | M6 | P1 | 開獎時間官方出處 | L-A08 | BLOCKED | 解除：讀到官方原文（Owner 開台彩問答頁確認）；目前僅摘要 20:30 | Issue | 出處與核實日 |
| T-31 | M6 | P2 | 開獎後 4 小時自動更新（D-035，SPEC 8.5） | L-A02 | BLOCKED | 解除：T-56、T-38、T-67 | `.github/`、`data/` | L-A07 |
| T-55 | M6 | P2 | 資料健康頁（狀態、缺期、衝突、顯名）（[#59](https://github.com/Wen-2027/LOTTO_STUDIO/issues/59)） | L-A06 | REVIEW | 本批稽核；真實資料、瀏覽器版面未驗 | `ui/` | SPEC 8；L-A07 |
| T-57 | M6 | P3 | 更新失敗通知與 STALE 監看 | L-A02 | WAIT | T-31 | `data/` | 失敗情境實測 |
| T-58 | M7 | P3 | 雲端部署回復與休眠喚醒驗證（正式發布驗收） | L-A08 | WAIT | T-29 | Issue | 實測紀錄 |
| T-60 | M7 | P0 | 併入 `main`（正式版本） | L-A04 | WAIT | T-59、L-A00 驗收 | `main` | 正式網址與回復點 |
| T-03 | M7 | P1 | `main`／`next` 分支保護 | Owner | BLOCKED | 解除：Owner 設定（步驟 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37)） | GitHub 設定 | API 顯示 protected |
| T-59 | M7 | P1 | G-REL 發布清單與發布稽核 | L-A04、L-A07 | WAIT | T-03、T-08、M1～M6（T-44 除外） | Issue | PASS |
| T-63 | M8 | P2 | 117 年起開獎日程 | L-A02 | WAIT | 官方公告發布 | `data/schedule.py` | 出處與測試 |
| T-64 | M8 | P4 | 回測效能（大樂透走步每期約 2.4 秒）（[#46](https://github.com/Wen-2027/LOTTO_STUDIO/issues/46)） | L-A05 | REVIEW | 本批稽核；690MB 環境未驗 | `engine/`、`backtest/` | 前後量測、結果不變；L-A07 |

## 施工中紀錄
未列者無有效租約、修復 0；`claude/lock-*` 分支不刪，是否持有以本表為準。心跳以可觀察進展為準（GOVERNANCE 6.1）。

| ID | 鎖／代次 | 租約到期（UTC） | 心跳 | 修復 |
|---|---|---|---|---|
| T-70 | `claude/lock-T-70-g1` | 15:45 | 派工 | 0 |
| T-54 | `claude/lock-T-54-g1` | 15:55 | 派工 | 0 |
| T-72 | `claude/lock-T-72-g1` | 16:15 | 派工 | 0 |

## 已完成（保留證據，不重做）
逐項驗收連結見[前版本表](https://github.com/Wen-2027/LOTTO_STUDIO/blob/4719b6ae78ca0b4448ef1d0bf3c240b132a9a0bc/CHECKPOINT.md)；T-27 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/35#issuecomment-8028226254)；T-26、T-28 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/38#issuecomment-8032461852)；T-23、T-30、T-34、T-36 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/48#issuecomment-8032795988)；T-39 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/51#issuecomment-8033145895)；T-33、T-61、T-65 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/52#issuecomment-8033379785)；T-18 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/55#issuecomment-8033636685)；T-45、T-62 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/57#issuecomment-8034119262)；T-32、T-66 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/58#issuecomment-8034536948)；T-40、T-67、T-69 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/61#issuecomment-8035097962)（NAS 未上機）。T-05 併入 T-10。

| M | 任務 |
|---|---|
| M0 | T-01、T-04、T-09、T-14、T-15、T-19、T-33、T-34 |
| M7（提前完成） | T-62 |
| M1 | T-66、T-07、T-11、T-12、T-13、T-16、T-17、T-20、T-21、T-24、T-25、T-26、T-27、T-28、T-61 |
| M3、M5 | T-45、T-23、T-30、T-65 |
| M2 | T-40、T-67、T-69、T-32、T-06、T-18、T-22、T-36、T-39 |

## 發布前置（只擋進 `main`，D-021）
T-08、T-03，另見 T-59。

## 自主續工
每小時排程＋事件喚醒（GOVERNANCE 6.1）。實測證據、未驗項與巡檢紀錄見 [#40](https://github.com/Wen-2027/LOTTO_STUDIO/issues/40)。帳號額度中斷後的自動恢復未實測。
