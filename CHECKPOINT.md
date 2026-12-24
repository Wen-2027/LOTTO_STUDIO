# CHECKPOINT｜唯一交接入口

更新：2026-12-24 UTC。階段：**M1 Streamlit Beta**（[BLUEPRINT](BLUEPRINT.md)）。部署 0。下一交付：Beta 公開網址（T-29、T-35）。

## 基準
[SPEC](SPEC.md) v1.3 施工基準。`main`＝7667446。最新 SHA 以 git 為準。

## 資料現況
大樂透、威力彩：真實資料 0 筆，最早／最新日期與缺期數未知。匯入程式已併入 `next`，未以真實檔案驗證。
72921 索引已由 data.gov.tw 取得（20 個年度 ZIP，民國 96～115）；下載主機已放行。連結檔本機下載、保存、分析經 L-A00 有條件接受（D-029、D-031：限私人使用、標記授權未完全核實）；原始資料不入公開庫（再散布權利未確認）。

## 任務池（唯一）
任務 T-01～T-65 共 65 號（T-05 併入，有效 64）：DONE 20、LEASED 2、REVIEW 6、READY 6、WAIT 19、BLOCKED 11。

| ID | M | P | 任務 | 角色 | 狀態 | 依賴／解除條件 | 可寫範圍 | 驗收／證據 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-08 | M0 | P1 | L-A00 驗收 SPEC 八項與治理文件；Owner 確認 CONSTITUTION | L-A00、Owner | BLOCKED | 解除：簽核留言；證據包 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37) | Issue | 簽核留言 |
| T-33 | M0 | P1 | 自主巡檢與續工（D-038、D-039，[#40](https://github.com/Wen-2027/LOTTO_STUDIO/issues/40)） | L-A04 | LEASED | — | 治理文件、排程 | 定時、事件、施工、續工、恢復實測；L-A07 |
| T-34 | M0 | P1 | 路線圖與任務池（D-040，[#41](https://github.com/Wen-2027/LOTTO_STUDIO/issues/41)） | L-A04 | LEASED | — | 治理文件、`tools/` | L-A07 |
| T-02 | M0 | P4 | L-A00 GitHub 雙向通訊核證 | L-A00 | BLOCKED | 解除：L-A00 以 GitHub 回覆；現由 Owner 轉達 | Issue | 回覆含讀到的 SHA |
| T-26 | M1 | P0 | 持鎖併發與記憶體（[#32](https://github.com/Wen-2027/LOTTO_STUDIO/issues/32)） | L-A05 | REVIEW | PR [#38](https://github.com/Wen-2027/LOTTO_STUDIO/pull/38) 稽核 | `engine/` | 併發實測；L-A07 |
| T-28 | M1 | P0 | Beta 介面：尚未啟用、併發提示、360px | L-A06 | REVIEW | 同上 | `ui/` | L-A07 |
| T-29 | M1 | P0 | 建立 Streamlit Beta APP（步驟 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37)） | Owner | WAIT | T-26、T-28 併入 `next` | Streamlit 帳號 | 公開網址 |
| T-35 | M1 | P0 | 雲端實測：兩彩種選號、360px、手機、記憶體、冷啟動 | L-A04、L-A08 | WAIT | T-29 | Issue | 實測紀錄與截圖 |
| T-61 | M1 | P3 | Beta 使用說明（[#44](https://github.com/Wen-2027/LOTTO_STUDIO/issues/44)） | L-A01 | READY | — | `README.md` | 不含預測宣稱；L-A07 |
| T-10 | M2 | P0 | 歷史資料取得（[#9](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9)，D-027、D-031） | L-A02 | BLOCKED | 解除：年度檔主機 robots.txt 可讀（現 503）；排程每日 UTC 00:21／06:21／12:21／18:21 由 L-A04 通知 L-A02 重試；上次 07:54 | `data/`、`scripts/` | 年度、筆數、授權依據、缺期；L-A07 |
| T-38 | M2 | P0 | 首批真實資料解析、欄位對應、健康報告 | L-A02 | WAIT | T-10 | `data/` | G-DATA（SPEC 8.3）；L-A07 |
| T-32 | M2 | P1 | 永久儲存架構研究（[#39](https://github.com/Wen-2027/LOTTO_STUDIO/issues/39)） | L-A02、L-A08 | REVIEW | 研究已交付，待 L-A00 裁示 | Issue | 推薦架構與風險 |
| T-36 | M2 | P1 | 大樂透 116 年日程與春節加開 | L-A02 | REVIEW | 下一批稽核 | `data/schedule.py` | 官方出處、測試；L-A07 |
| T-43 | M2 | P1 | 再散布與第三方雲端書面依據 | Owner、L-A00 | BLOCKED | 解除：寄出詢問稿（[#3](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3)）與裁示 | Issue | 書面回覆 |
| T-37 | M2 | P2 | 威力彩 113～116 年開獎日程官方出處 | L-A02 | BLOCKED | 解除：取得官方公告 | `data/schedule.py` | 出處與測試 |
| T-39 | M2 | P2 | 單一更新指令：增量、缺期補抓、指定範圍（[#42](https://github.com/Wen-2027/LOTTO_STUDIO/issues/42)） | L-A02 | READY | ZIP 欄位對應留待 T-38 | `data/`、`scripts/` | 抽象輸入測試含錯誤路徑；L-A07 |
| T-41 | M2 | P2 | 私人永久儲存部署（建議 NAS） | L-A02、Owner | BLOCKED | 解除：L-A00 裁示、Owner 提供 NAS 資訊 | 部署腳本 | 不開入站埠、隔離 STOCK_FUND |
| T-40 | M2 | P3 | 版本化快照、雜湊清單與還原驗證指令 | L-A02 | WAIT | T-32 裁示 | `data/`、`scripts/` | 還原比對一致 |
| T-42 | M2 | P3 | 備份 3-2-1 與還原演練 | L-A02 | WAIT | T-41 | 部署腳本 | 一次成功還原紀錄 |
| T-44 | M2 | P4 | 第二合法來源交叉核對（Q11） | L-A02 | WAIT | 出現第二個已確認權利的來源 | `data/` | 衝突隔離測試 |
| T-30 | M3 | P2 | 主號歷史統計與回測純函式 | L-A03 | REVIEW | 下一批稽核 | `stats/`、`backtest/` | SPEC 6.1～6.3；L-A07 |
| T-45 | M3 | P2 | 本機私人資料載入層（公開部署無資料即尚未啟用）（[#43](https://github.com/Wen-2027/LOTTO_STUDIO/issues/43)） | L-A06 | READY | 資料契約已定（SPEC 5.1、8） | `ui/`、`tests/unit/test_ui_*` | 缺檔、壞檔、雜湊不符皆安全；不連網；L-A07 |
| T-46 | M3 | P2 | 統計頁：主號分布、特別號／第二區面板、樣本與截止期 | L-A06 | WAIT | T-30 併入、T-45 | `ui/` | UI_UX；L-A07 |
| T-47 | M3 | P2 | 以真實資料驗收統計與均勻性檢定 | L-A03 | WAIT | T-38、T-46 | `tests/` | 結果與資料雜湊紀錄 |
| T-48 | M4 | P2 | S06、S07、S13 啟用；真實歷史可行性與預設值 | L-A05 | WAIT | T-38、T-45 | `engine/`、`ui/` | SPEC 1.4 重測；L-A07 |
| T-50 | M4 | P3 | 雲端引擎耗時與併發容量 | L-A05 | WAIT | T-35 | `engine/` | 雲端量測 |
| T-49 | M4 | P4 | SPEC 以外的策略管理範圍 | L-A00 | BLOCKED | 解除：L-A00 定義需求 | SPEC | 裁示 |
| T-23 | M5 | P2 | 特別號／第二區回測；報告列出超時期別 | L-A05 | REVIEW | 超時期別欄位已交付，下一批稽核；實際回測待 G-DATA | `backtest/`、`tests/unit/test_backtest_*` | 走步、無洩漏；L-A07 |
| T-65 | M5 | P2 | 回測報告標記放寬精修牆鐘上限（`auto_relax` 重現性）（[#47](https://github.com/Wen-2027/LOTTO_STUDIO/issues/47)） | L-A05 | READY | — | `backtest/`、`engine/` | 測試；不改選號語意；L-A07 |
| T-51 | M5 | P2 | 回測頁：設定、期間、結果、隨機基準 | L-A06 | WAIT | T-23、T-30 併入、T-45 | `ui/` | SPEC 6.3；L-A07 |
| T-52 | M5 | P2 | 113 年起獎級規則原文與版本化 | L-A08 | BLOCKED | 解除：Owner 手動下載規則原文（來源禁自動取得） | `domain/prizes.py` | 官方出處；L-A07 |
| T-53 | M5 | P2 | 真實走步回測與報告 | L-A03 | WAIT | T-38、T-51 | 報告 | 重現與洩漏測試 |
| T-54 | M5 | P3 | 依歷史期別批次對獎 | L-A06 | WAIT | T-45 | `ui/` | 無資料時尚未啟用；L-A07 |
| T-56 | M6 | P1 | 開獎時間官方出處 | L-A08 | BLOCKED | 解除：讀到官方原文（Owner 開台彩問答頁確認）；目前僅摘要 20:30 | Issue | 出處與核實日 |
| T-31 | M6 | P2 | 開獎後 4 小時自動更新（D-035，SPEC 8.5） | L-A02 | BLOCKED | 解除：T-56、儲存裁示、T-38 | `.github/`、`data/` | L-A07 |
| T-55 | M6 | P2 | 資料健康頁（狀態、缺期、衝突、顯名） | L-A06 | WAIT | T-45 | `ui/` | SPEC 8；L-A07 |
| T-57 | M6 | P3 | 更新失敗通知與 STALE 監看 | L-A02 | WAIT | T-31 | `data/` | 失敗情境實測 |
| T-58 | M6 | P3 | 部署回復與休眠喚醒驗證 | L-A08 | WAIT | T-35 | Issue | 實測紀錄 |
| T-60 | M7 | P0 | 併入 `main`、正式部署 v1.0 | L-A04 | WAIT | T-59、L-A00 驗收 | `main` | 正式網址與回復點 |
| T-03 | M7 | P1 | `main`／`next` 分支保護 | Owner | BLOCKED | 解除：Owner 設定（步驟 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37)） | GitHub 設定 | API 顯示 protected |
| T-59 | M7 | P1 | G-REL 發布清單與發布稽核 | L-A04、L-A07 | WAIT | T-03、T-08、M1～M6 | Issue | PASS |
| T-62 | M7 | P3 | 相依套件雜湊鎖定與安全更新（[#45](https://github.com/Wen-2027/LOTTO_STUDIO/issues/45)） | L-A04 | READY | — | `requirements.txt` | CI 通過；L-A07 |
| T-63 | M8 | P2 | 117 年起開獎日程 | L-A02 | WAIT | 官方公告發布 | `data/schedule.py` | 出處與測試 |
| T-64 | M8 | P4 | 回測效能（大樂透走步每期約 2.4 秒）（[#46](https://github.com/Wen-2027/LOTTO_STUDIO/issues/46)） | L-A05 | READY | — | `backtest/` | 前後量測、結果不變；L-A07 |

## 施工中紀錄
未列者無有效租約、修復 0；`claude/lock-*` 分支不刪，是否持有以本表為準。心跳以可觀察進展為準（GOVERNANCE 6.1）。

| ID | 鎖／代次 | 租約到期（UTC） | 心跳 | 修復 |
|---|---|---|---|---|
| T-33、T-34 | 工程主會話 | 13:36 | 本批提交 | 0 |

## 已完成（保留證據，不重做）
逐項驗收連結見[前版本表](https://github.com/Wen-2027/LOTTO_STUDIO/blob/4719b6ae78ca0b4448ef1d0bf3c240b132a9a0bc/CHECKPOINT.md)；T-27 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/35#issuecomment-8028226254)。T-05 併入 T-10。

| M | 任務 |
|---|---|
| M0 | T-01、T-04、T-09、T-14、T-15、T-19 |
| M1 | T-07、T-11、T-12、T-13、T-16、T-17、T-20、T-21、T-24、T-25、T-27 |
| M2 | T-06、T-18、T-22 |

## 發布前置（只擋進 `main`，D-021）
T-08、T-03、T-26、T-28，另見 T-59。

## 自主續工
每小時排程＋事件喚醒（GOVERNANCE 6.1）。實測證據、未驗項與巡檢紀錄見 [#40](https://github.com/Wen-2027/LOTTO_STUDIO/issues/40)。帳號額度中斷後的自動恢復未實測。
