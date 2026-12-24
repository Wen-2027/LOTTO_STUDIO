# CHECKPOINT｜唯一交接入口

更新：2026-12-24 UTC。階段：**Streamlit Beta 部署準備（D-034）**（[BLUEPRINT](BLUEPRINT.md)）。S4 選號頁已併入 `next`，S2 受阻；部署 0。

## 基準
[SPEC](SPEC.md) v1.3 施工基準。`main`＝7667446。最新 SHA 以 git 為準。

## 資料現況
大樂透、威力彩：真實資料 0 筆，最早／最新日期與缺期數未知。匯入程式已併入 `next`，未以真實檔案驗證。
72921 索引已由 data.gov.tw 取得（20 個年度 ZIP，民國 96～115）；下載主機已放行。連結檔本機下載、保存、分析經 L-A00 有條件接受（D-029、D-031：限私人使用、標記授權未完全核實）；原始資料不入公開庫（再散布權利未確認）。

## 任務池（唯一）
| ID | 任務 | 角色 | 狀態 | 可寫路徑 | 依賴／解除條件 | 驗收 |
|---|---|---|---|---|---|---|
| T-10 | S2 歷史資料取得（#9，D-027） | L-A02 | BLOCKED | `src/lotto_studio/data/`、`scripts/`、`tests/unit/test_data_*`、`/data/`（僅限授權已確認） | 解除：年度檔主機 robots.txt 可讀（現回 503）；每 6 小時重試 | 端點、年度、筆數、授權依據、缺期；L-A07 |
| T-23 | 特別號／第二區對獎回測（D-025 Q7） | L-A05 | REVIEW | `src/lotto_studio/backtest/`、`tests/unit/test_backtest_*` | 純函式已交付，待下一批稽核；實際回測待 G-DATA | 走步、無洩漏；L-A07 |
| T-26 | 主求解持鎖最長 30 秒，影響併發請求 | L-A05 | REVIEW | `src/lotto_studio/engine/`、`tests/unit/test_engine_*`（[Issue](https://github.com/Wen-2027/LOTTO_STUDIO/issues/32)） | 併發測試與記憶體修正本批送審 | 併發實測；L-A07 |
| T-28 | Beta 介面：尚未啟用標示、併發提示、360px（D-034） | L-A06 | REVIEW | `src/lotto_studio/ui/`、`streamlit_app.py`、`.streamlit/`、`tests/unit/test_ui_*` | 本批 PR 稽核中 | L-A07 |
| T-29 | Streamlit Beta 建立 APP 與分支保護（D-034） | Owner | BLOCKED | GitHub／Streamlit 帳號設定 | 解除：T-26、T-28 併入 `next` 後由 Owner 操作（步驟見 Issue） | Beta 網址可操作 |
| T-30 | 主號歷史統計與回測（SPEC 項目四、六） | L-A05、L-A06 | REVIEW | `src/lotto_studio/`、`tests/unit/` | 純函式已交付，待下一批稽核；實際回測待 G-DATA | 走步、無洩漏；L-A07 |
| T-31 | 開獎後 4 小時自動更新（D-035，SPEC 8.5） | L-A02 | BLOCKED | `.github/`、`src/lotto_studio/data/`、`tests/unit/test_data_*` | 解除：開獎時間出處、資料保存位置裁示、T-10 取得首批資料；正式版前處理 | L-A07 |
| T-32 | 永久資料儲存架構研究（D-037，[Issue](https://github.com/Wen-2027/LOTTO_STUDIO/issues/39)） | L-A02、L-A08 | REVIEW | Issue 留言（落檔由 L-A04） | 研究已交付，待 L-A00 裁示 | 交 L-A00 審核 |
| T-33 | 自主巡檢與續工機制（D-038，[Issue](https://github.com/Wen-2027/LOTTO_STUDIO/issues/40)） | L-A04 | LEASED | 根目錄治理文件、排程 | — | 實測證據；L-A07 |

已完成（逐項稽核連結見[前版本表](https://github.com/Wen-2027/LOTTO_STUDIO/blob/4719b6ae78ca0b4448ef1d0bf3c240b132a9a0bc/CHECKPOINT.md)）：T-01、T-04、T-06、T-07、T-09、T-11～T-22、T-24、T-25；T-27（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/35#issuecomment-8028226254)）。

終驗證據與發布前置清單：[Issue #37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37)。

原 T-05 併入 T-10。S3b 待 SPEC 第 8 節 G-DATA（Q11 見 D-024）。#9 匯入前 P3 已修。跨年缺期採方案 A（D-025）。回測另需版本化官方獎級規則。

## 發布前置（只擋進 `main`，不擋開發，D-021）
L-A00 對 SPEC 八項全文驗收（D-022）；L-A00 對治理文件 ACK；Owner 確認 CONSTITUTION；`main`／`next` 分支保護（Owner 設定）；T-26、T-28 完成。

## Agent 啟用
| 角色 | 狀態 |
|---|---|
| L-A02 | 啟用（T-10 受阻） |
| L-A04 | 啟用（工程主會話） |
| L-A05 | 回測純函式已交付（子代理）；舊獨立會話閒置不再派工 |
| L-A06 | T-28 稽核中 |
| L-A01、L-A08 | 本輪任務完成 |
| L-A07 | 按需啟用（稽核時） |
| L-A00 | 裁示由 Owner 轉達；GitHub 通道 NOT VERIFIED |

## 自主續工
雙觸發（[GOVERNANCE](GOVERNANCE.md) 6.1、D-038）：每小時排程＋事件喚醒。實測證據與未驗項見 [T-33](https://github.com/Wen-2027/LOTTO_STUDIO/issues/40)。額度中斷後的自動恢復未實測。

## 下一步
T-26、T-28 → CI＋L-A07 → 併 `next` → Owner 依步驟建立 Beta（T-29）→ 雲端實測。T-10：robots.txt 可讀即下載 115 起並回報。
仍缺：113 年起獎級規則原文、真實開獎資料（T-23、T-30）。
