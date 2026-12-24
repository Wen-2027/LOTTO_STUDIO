# CHECKPOINT｜唯一交接入口

更新：2026-12-24 UTC。階段：**SPEC v1.3 差額修復（D-025）＋平行施工**（[BLUEPRINT](BLUEPRINT.md)）。S4 選號頁已併入 `next`，S2 受阻；部署 0。

## 基準
[SPEC](SPEC.md) v1.2 施工基準。`main`＝7667446。最新 SHA 以 git 為準。

## 資料現況
大樂透、威力彩：真實資料 0 筆，最早／最新日期與缺期數未知。匯入程式已併入 `next`，未以真實檔案驗證。
資料集 72921 本身依政府資料開放授權條款第1版（D-027）；連結之外部檔案授權另行認定。`gaze.nta.gov.tw` 先前自本雲端與 GitHub runner 皆連線失敗（原因未核實），L-A02 重查中。

## 任務池（唯一）
| ID | 任務 | 角色 | 狀態 | 可寫路徑 | 依賴／解除條件 | 驗收 |
|---|---|---|---|---|---|---|
| T-01 | 治理初始化併入 `next` | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/2#issuecomment-8013582151)） | 根目錄文件、`tools/`、`tests/`、`.github/`、`.claude/` | — | CI＋指定 SHA 稽核 |
| T-04 | SPEC、UI_UX v1.0（#8） | L-A01、L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/7#issuecomment-8016637628)） | `SPEC.md`、`UI_UX.md` | L-A07 稽核 | 併入 `next`（D-022） |
| T-06 | 再利用詢問稿（#3） | L-A02 | DONE（[草稿](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8019868453)，未寄送） | 工作 Issue | — | 草稿交 Owner；不得代寄 |
| T-07 | Streamlit 條款與部署研究（#4） | L-A08 | REVIEW | `ARCHITECTURE.md` 第 3、5 節（由 L-A04 落檔） | 條款原文仍未讀到 | 附原文出處 |
| T-09 | S0 稽核後續（#6）；秘密樣式 P2 已併入 | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/23#issuecomment-8020117558)） | `tools/`、`tests/`、`.github/`、`requirements.txt`、`AGENTS.md`、`README.md`、`CHECKPOINT.md` | — | 負向測試＋L-A07 |
| T-10 | S2 歷史資料取得（#9，D-027） | L-A02 | READY | `src/lotto_studio/data/`、`scripts/`、`tests/unit/test_data_*`、`/data/`（僅限授權已確認） | 施工中；自主取得優先 | 端點、年度、筆數、授權依據、缺期；L-A07 |
| T-11 | S3a 選號引擎（#10） | L-A05 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/15#issuecomment-8017789585)） | `src/lotto_studio/domain/`、`engine/`、`tests/unit/test_engine_*` | — | 性質測試＋L-A07 |
| T-12 | S4 Streamlit UI（#16） | L-A06 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/18#issuecomment-8018417438)） | `src/lotto_studio/ui/`、`streamlit_app.py`、`.streamlit/`、`requirements.txt`、`tests/unit/test_ui_*` | — | 手機寬度可操作；L-A07 |
| T-13 | 上傳總量上限（#16，T-12 稽核 P2） | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/19#issuecomment-8019436458)） | `src/lotto_studio/ui/`、`tests/unit/test_ui_*` | 公開部署前須併入 | 實測超量被拒；L-A07 |
| T-14 | SPEC v1.3／UI_UX 依 D-025 修訂 | L-A01 | READY | `SPEC.md`、`UI_UX.md`、`BLUEPRINT.md`、`ARCHITECTURE.md`、`README.md` | 施工中；D-025 | 逐題對照原文；L-A07 |
| T-15 | Q11 落實與紀錄更正 | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/21#issuecomment-8019615973)） | `SPEC.md`、`DECISION_LOG.md`、`CHECKPOINT.md` | T-13 已併入 | 無文件稱推薦值已核准；L-A07 |
| T-16 | 引擎：條件通過比例 API | L-A05 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/21#issuecomment-8019615973)） | `src/lotto_studio/domain/`、`engine/`、`tests/unit/test_engine_*` | — | 同種子輸出不變；L-A07 |
| T-17 | UI：對獎命中、條件面板差額 | L-A06 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/22#issuecomment-8019819791)） | `src/lotto_studio/ui/`、`tests/unit/test_ui_*` | 獎級表待 T-18 | 360px；L-A07 |
| T-18 | 替代資料來源與獎級規則查證（#9） | L-A02 | DONE（[回報](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8018904254)） | 工作 Issue | 無權利已確認的替代來源；獎級規則 NOT VERIFIED | 網址、授權、可達性證據 |
| T-19 | 規格差額與引擎重新獨立驗收 | L-A07 | BLOCKED | PR 留言 | T-14、T-20、T-21 併成受審 head | 基準為 D-025 原文；可行性重新實測 |
| T-20 | 引擎與第二區統計依 D-025（Q1～Q10） | L-A05 | READY | `src/lotto_studio/domain/`、`engine/`、`stats/`、`tests/unit/test_engine_*`、`test_stats_*` | 施工中 | 性質測試、新版可行性實測；L-A07 |
| T-21 | UI 依 D-025 | L-A06 | BLOCKED | `src/lotto_studio/ui/`、`tests/unit/test_ui_*` | T-20 介面完成 | 360px；L-A07 |
| T-22 | `single_source`、衝突隔離、跨年缺期方案 A、分段；日程與獎級規則查證 | L-A02 | BLOCKED | `src/lotto_studio/data/`、`tests/unit/test_data_*`、Issue | 併行序：T-10 查證後 | 附官方出處；未核實即 GAP_UNVERIFIED；L-A07 |

原 T-05 併入 T-10。S3b 待 SPEC 第 8 節 G-DATA（Q11 見 D-024）。#9 匯入前 P3 已修。跨年缺期採方案 A（D-025）。回測另需版本化官方獎級規則。

## 發布前置（只擋進 `main`，不擋開發，D-021）
L-A00 對 SPEC 八項全文驗收（D-022）；L-A00 對治理文件 ACK；Owner 確認 CONSTITUTION；`main`／`next` 分支保護（Owner 設定）；T-14、T-20、T-21 完成且 T-19 PASS（D-025）。

## Agent 啟用
| 角色 | 狀態 |
|---|---|
| L-A02 | 啟用（T-10、T-22） |
| L-A04 | 啟用（工程主會話） |
| L-A01、L-A05 | 啟用（T-14、T-20） |
| L-A06 | 待 T-20（T-21） |
| L-A08 | 本輪任務完成 |
| L-A07 | 按需啟用（稽核時） |
| L-A00 | 裁示由 Owner 轉達；GitHub 通道 NOT VERIFIED |

原生 Agent Teams 實測不可用，改用跨會話訊息與子代理；不阻塞施工。

## 自主續工
事件驅動：PR 事件、跨會話訊息、Issue 指示喚醒後，依 [GOVERNANCE](GOVERNANCE.md) 第 6 節恢復，取第一個可做的 `READY`。額度中斷後的自動恢復未核證。

## 下一步
T-20、T-14、T-22 平行 → T-21 → 整合為單一 PR → T-19。施工契約與解讀：DECISION_LOG D-025、D-026。
仍缺外部輸入（不阻塞施工）：真實歷史資料（T-10 取得中；S3b）、官方遊戲規則原文（獎級回測）。
