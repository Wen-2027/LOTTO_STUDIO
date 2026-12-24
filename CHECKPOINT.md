# CHECKPOINT｜唯一交接入口

更新：2026-12-24 UTC。階段：**SPEC 差額修復（D-024）＋平行施工**（[BLUEPRINT](BLUEPRINT.md)）。S4 選號頁已併入 `next`，S2 受阻；部署 0。

## 基準
[SPEC](SPEC.md) v1.2 施工基準。`main`＝7667446。最新 SHA 以 git 為準。

## 資料現況
大樂透、威力彩：真實資料 0 筆，最早／最新日期與缺期數未知。匯入程式已併入 `next`，未以真實檔案驗證。
阻塞：`gaze.nta.gov.tw` 自本雲端與 GitHub runner 皆不可達（原因未核實）；下載檔授權範圍未確認。

## 任務池（唯一）
| ID | 任務 | 角色 | 狀態 | 可寫路徑 | 依賴／解除條件 | 驗收 |
|---|---|---|---|---|---|---|
| T-01 | 治理初始化併入 `next` | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/2#issuecomment-8013582151)） | 根目錄文件、`tools/`、`tests/`、`.github/`、`.claude/` | — | CI＋指定 SHA 稽核 |
| T-04 | SPEC、UI_UX v1.0（#8） | L-A01、L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/7#issuecomment-8016637628)） | `SPEC.md`、`UI_UX.md` | L-A07 稽核 | 併入 `next`（D-022） |
| T-06 | 再利用詢問稿（#3） | L-A02 | DONE（[草稿](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8019868453)，未寄送） | 工作 Issue | — | 草稿交 Owner；不得代寄 |
| T-07 | Streamlit 條款與部署研究（#4） | L-A08 | REVIEW | `ARCHITECTURE.md` 第 3、5 節（由 L-A04 落檔） | 條款原文仍未讀到 | 附原文出處 |
| T-09 | S0 稽核後續（#6）；秘密樣式 P2 已併入 | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/23#issuecomment-8020117558)） | `tools/`、`tests/`、`.github/`、`requirements.txt`、`AGENTS.md`、`README.md`、`CHECKPOINT.md` | — | 負向測試＋L-A07 |
| T-10 | S2 歷史資料（#9） | L-A02 | BLOCKED | `src/lotto_studio/data/`、`scripts/`、`tests/unit/test_data_*`、`/data/`（僅限權利已確認） | 解除：Owner 提供官方索引 CSV | 日期、筆數、缺期；L-A07 |
| T-11 | S3a 選號引擎（#10） | L-A05 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/15#issuecomment-8017789585)） | `src/lotto_studio/domain/`、`engine/`、`tests/unit/test_engine_*` | — | 性質測試＋L-A07 |
| T-12 | S4 Streamlit UI（#16） | L-A06 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/18#issuecomment-8018417438)） | `src/lotto_studio/ui/`、`streamlit_app.py`、`.streamlit/`、`requirements.txt`、`tests/unit/test_ui_*` | — | 手機寬度可操作；L-A07 |
| T-13 | 上傳總量上限（#16，T-12 稽核 P2） | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/19#issuecomment-8019436458)） | `src/lotto_studio/ui/`、`tests/unit/test_ui_*` | 公開部署前須併入 | 實測超量被拒；L-A07 |
| T-14 | Q1～Q10 逐題差額表與修正 | L-A01、L-A04 | BLOCKED | `SPEC.md`、`DECISION_LOG.md`、`src/`、`tests/` | 解除：Owner／L-A00 提供裁示原文 | 每題原文／SPEC／引擎／UI／測試 |
| T-15 | Q11 落實與紀錄更正 | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/21#issuecomment-8019615973)） | `SPEC.md`、`DECISION_LOG.md`、`CHECKPOINT.md` | T-13 已併入 | 無文件稱推薦值已核准；L-A07 |
| T-16 | 引擎：條件通過比例 API | L-A05 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/21#issuecomment-8019615973)） | `src/lotto_studio/domain/`、`engine/`、`tests/unit/test_engine_*` | — | 同種子輸出不變；L-A07 |
| T-17 | UI：對獎命中、條件面板差額 | L-A06 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/22#issuecomment-8019819791)） | `src/lotto_studio/ui/`、`tests/unit/test_ui_*` | 獎級表待 T-18 | 360px；L-A07 |
| T-18 | 替代資料來源與獎級規則查證（#9） | L-A02 | DONE（[回報](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8018904254)） | 工作 Issue | 無權利已確認的替代來源；獎級規則 NOT VERIFIED | 網址、授權、可達性證據 |
| T-19 | 規格差額與引擎重新獨立驗收 | L-A07 | BLOCKED | PR 留言 | T-14～T-17 | 基準為裁示原文 |

原 T-05 併入 T-10。S3b 待 SPEC 第 8 節 G-DATA（Q11 見 D-024）。#9 匯入前 P3 已修。年末缺期驗證方式待 L-A00／Owner 裁示（[Issue #1](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8019879081)）。

## 發布前置（只擋進 `main`，不擋開發，D-021）
L-A00 對 SPEC 八項全文驗收（D-022）；L-A00 對治理文件 ACK；Owner 確認 CONSTITUTION；`main`／`next` 分支保護（Owner 設定）；T-14 修正完成且 T-19 PASS（D-024）。

## Agent 啟用
| 角色 | 狀態 |
|---|---|
| L-A02 | 待命（資料受阻） |
| L-A04 | 啟用（工程主會話） |
| L-A01、L-A05、L-A06、L-A08 | 本輪任務完成 |
| L-A07 | 按需啟用（稽核時） |
| L-A00 | 裁示由 Owner 轉達；GitHub 通道 NOT VERIFIED |

原生 Agent Teams 實測不可用，改用跨會話訊息與子代理；不阻塞施工。

## 自主續工
事件驅動：PR 事件、跨會話訊息、Issue 指示喚醒後，依 [GOVERNANCE](GOVERNANCE.md) 第 6 節恢復，取第一個可做的 `READY`。額度中斷後的自動恢復未核證。

## 下一步
目前無可做的 `READY`，下列工作各等一項外部輸入（Owner／L-A00）：
- Q1～Q10 裁示原文 → T-14、T-19。
- 官方索引 CSV → T-10 → S3b。
- 官方遊戲規則 PDF → 獎級表。
- 年末缺期驗證方式裁示 → G-DATA。
