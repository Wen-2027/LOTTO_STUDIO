# CHECKPOINT｜唯一交接入口

更新：2026-12-24 UTC。階段：**SPEC v1.3 與 P2 修正已併入 `next`；取得首批資料中**（[BLUEPRINT](BLUEPRINT.md)）。S4 選號頁已併入 `next`，S2 受阻；部署 0。

## 基準
[SPEC](SPEC.md) v1.3 施工基準。`main`＝7667446。最新 SHA 以 git 為準。

## 資料現況
大樂透、威力彩：真實資料 0 筆，最早／最新日期與缺期數未知。匯入程式已併入 `next`，未以真實檔案驗證。
72921 索引已由 data.gov.tw 取得（20 個年度 ZIP，民國 96～115）；下載主機已放行。連結檔本機下載、保存、分析經 L-A00 有條件接受（D-029、D-031：限私人使用、標記授權未完全核實）；原始資料不入公開庫（再散布權利未確認）。

## 任務池（唯一）
| ID | 任務 | 角色 | 狀態 | 可寫路徑 | 依賴／解除條件 | 驗收 |
|---|---|---|---|---|---|---|
| T-01 | 治理初始化併入 `next` | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/2#issuecomment-8013582151)） | 根目錄文件、`tools/`、`tests/`、`.github/`、`.claude/` | — | CI＋指定 SHA 稽核 |
| T-04 | SPEC、UI_UX v1.0（#8） | L-A01、L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/7#issuecomment-8016637628)） | `SPEC.md`、`UI_UX.md` | L-A07 稽核 | 併入 `next`（D-022） |
| T-06 | 再利用詢問稿（#3） | L-A02 | DONE（[草稿](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8019868453)，未寄送） | 工作 Issue | — | 草稿交 Owner；不得代寄 |
| T-07 | Streamlit 條款與部署研究（#4） | L-A08 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/33#issuecomment-8027747994)） | `ARCHITECTURE.md` 第 3、5 節（由 L-A04 落檔） | 條款原文已讀（D-032） | 附原文出處 |
| T-09 | S0 稽核後續（#6）；秘密樣式 P2 已併入 | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/23#issuecomment-8020117558)） | `tools/`、`tests/`、`.github/`、`requirements.txt`、`AGENTS.md`、`README.md`、`CHECKPOINT.md` | — | 負向測試＋L-A07 |
| T-10 | S2 歷史資料取得（#9，D-027） | L-A02 | BLOCKED | `src/lotto_studio/data/`、`scripts/`、`tests/unit/test_data_*`、`/data/`（僅限授權已確認） | 解除：年度檔主機 robots.txt 可讀（現回 503）；每 6 小時重試 | 端點、年度、筆數、授權依據、缺期；L-A07 |
| T-11 | S3a 選號引擎（#10） | L-A05 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/15#issuecomment-8017789585)） | `src/lotto_studio/domain/`、`engine/`、`tests/unit/test_engine_*` | — | 性質測試＋L-A07 |
| T-12 | S4 Streamlit UI（#16） | L-A06 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/18#issuecomment-8018417438)） | `src/lotto_studio/ui/`、`streamlit_app.py`、`.streamlit/`、`requirements.txt`、`tests/unit/test_ui_*` | — | 手機寬度可操作；L-A07 |
| T-13 | 上傳總量上限（#16，T-12 稽核 P2） | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/19#issuecomment-8019436458)） | `src/lotto_studio/ui/`、`tests/unit/test_ui_*` | 公開部署前須併入 | 實測超量被拒；L-A07 |
| T-14 | SPEC v1.3 與文件依 D-025 修訂（#25） | L-A01 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/29#issuecomment-8023930021)） | `SPEC.md`、`UI_UX.md`、`BLUEPRINT.md`、`ARCHITECTURE.md`、`README.md` | 已併入 `next` | 逐題對照原文；L-A07 |
| T-15 | Q11 落實與紀錄更正 | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/21#issuecomment-8019615973)） | `SPEC.md`、`DECISION_LOG.md`、`CHECKPOINT.md` | T-13 已併入 | 無文件稱推薦值已核准；L-A07 |
| T-16 | 引擎：條件通過比例 API | L-A05 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/21#issuecomment-8019615973)） | `src/lotto_studio/domain/`、`engine/`、`tests/unit/test_engine_*` | — | 同種子輸出不變；L-A07 |
| T-17 | UI：對獎命中、條件面板差額 | L-A06 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/22#issuecomment-8019819791)） | `src/lotto_studio/ui/`、`tests/unit/test_ui_*` | 獎級表待 T-18 | 360px；L-A07 |
| T-18 | 替代資料來源與獎級規則查證（#9） | L-A02 | DONE（[回報](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8018904254)） | 工作 Issue | 無權利已確認之替代來源；獎級規則、開獎日程續查（D-031） | 網址、授權、可達性證據 |
| T-19 | 規格差額與引擎重新獨立驗收 | L-A07 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/29#issuecomment-8023930021)） | PR 留言 | 已併入 `next` | 基準為 D-025 原文；可行性重新實測 |
| T-20 | 引擎與第二區統計依 D-025（#26） | L-A05 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/29#issuecomment-8023930021)） | `src/lotto_studio/domain/`、`engine/`、`stats/`、`tests/unit/test_engine_*`、`test_stats_*` | 已併入 `next` | 性質測試、新版可行性實測；L-A07 |
| T-21 | UI 依 D-025（#27） | L-A06 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/29#issuecomment-8023930021)） | `src/lotto_studio/ui/`、`tests/unit/test_ui_*` | 已併入 `next` | 360px；L-A07 |
| T-22 | `single_source`、衝突隔離、跨年缺期方案 A、分段；日程與獎級規則查證 | L-A02 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/29#issuecomment-8023930021)） | `src/lotto_studio/data/`、`tests/unit/test_data_*`、Issue | 已併入 `next` | 附官方出處；未核實即 GAP_UNVERIFIED；L-A07 |
| T-23 | 特別號／第二區對獎回測（D-025 Q7） | L-A05 | BLOCKED | `src/lotto_studio/backtest/`、`tests/unit/test_backtest_*` | 解除：真實資料通過 G-DATA＋官方獎級規則版本化 | 走步、無洩漏；L-A07 |
| T-24 | PR #29 稽核 P2（部署前：放寬精修上限；首次 `register` 前：D-030）與 P3 | L-A05、L-A02、L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/30#issuecomment-8025058521)） | `src/lotto_studio/`、`tests/unit/`、`SPEC.md`、紀錄檔 | 已併入 `next` | L-A07 |
| T-25 | 官方獎級規則、開獎日程、Streamlit 條款原文查證（D-031） | L-A08 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/33#issuecomment-8027747994)） | `ARCHITECTURE.md`、`SPEC.md`、`domain/prizes.py`、`data/` 日程 | 已併入 `next`；113 年起獎級原文未取得 | 原文出處；L-A07 |
| T-26 | 主求解持鎖最長 30 秒，影響併發請求 | L-A05 | LEASED | `src/lotto_studio/engine/`、`tests/unit/test_engine_*`（[Issue](https://github.com/Wen-2027/LOTTO_STUDIO/issues/32)） | 程式已併入 `next`；解除：D-034 裁示 | 併發實測；L-A07 |
| T-27 | UI 顯示版本化獎級（[Issue](https://github.com/Wen-2027/LOTTO_STUDIO/issues/34)） | L-A06 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/35#issuecomment-8028226254)） | `src/lotto_studio/ui/`、`tests/unit/test_ui_*` | — | 360px；L-A07 |

原 T-05 併入 T-10。S3b 待 SPEC 第 8 節 G-DATA（Q11 見 D-024）。#9 匯入前 P3 已修。跨年缺期採方案 A（D-025）。回測另需版本化官方獎級規則。

## 發布前置（只擋進 `main`，不擋開發，D-021）
L-A00 對 SPEC 八項全文驗收（D-022）；L-A00 對治理文件 ACK；Owner 確認 CONSTITUTION；`main`／`next` 分支保護（Owner 設定）；T-26（D-034）完成。

## Agent 啟用
| 角色 | 狀態 |
|---|---|
| L-A02 | 啟用（T-10 受阻） |
| L-A04 | 啟用（工程主會話） |
| L-A05 | 待 D-034 |
| L-A06 | 啟用（T-27） |
| L-A01、L-A08 | 本輪任務完成 |
| L-A07 | 按需啟用（稽核時） |
| L-A00 | 裁示由 Owner 轉達；GitHub 通道 NOT VERIFIED |

## 自主續工
事件驅動：PR 事件、跨會話訊息、Issue 指示喚醒後，依 [GOVERNANCE](GOVERNANCE.md) 第 6 節恢復，取第一個可做的 `READY`。額度中斷後的自動恢復未核證。

## 下一步
本批 PR（T-27、D-034 紀錄）→ CI＋L-A07 → 併 `next`。T-10：robots.txt 可讀即下載 115 起並回報。D-034 待裁示。
仍缺：113 年起獎級規則原文、真實開獎資料（T-23 回測）。
