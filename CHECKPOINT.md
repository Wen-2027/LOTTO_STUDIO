# CHECKPOINT｜唯一交接入口

更新：2026-12-24 UTC。階段：**S2＋S3a 平行施工**（[BLUEPRINT](BLUEPRINT.md)）。產品程式 0、部署 0。

## 基準
[SPEC](SPEC.md) v1.0 施工基準（D-019）。`main`＝7667446。最新 SHA 以 git 為準。

## 資料現況
大樂透、威力彩：真實資料 0 筆，最早／最新日期與缺期數未知。
阻塞：官方下載主機 `gaze.nta.gov.tw` 已放行但 TLS 交握被重置（原因未定）；下載檔授權範圍未確認。

## 任務池（唯一）
| ID | 任務 | 角色 | 狀態 | 可寫路徑 | 依賴／解除條件 | 驗收 |
|---|---|---|---|---|---|---|
| T-01 | 治理初始化併入 `next` | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/2#issuecomment-8013582151)） | 根目錄文件、`tools/`、`tests/`、`.github/`、`.claude/` | — | CI＋指定 SHA 稽核 |
| T-04 | SPEC、UI_UX v1.0（#8） | L-A01、L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/7#issuecomment-8016637628)） | `SPEC.md`、`UI_UX.md` | L-A07 稽核 | 併入 `next`（D-022） |
| T-06 | 再利用詢問稿（#3） | L-A02 | READY | 工作 Issue | — | 草稿交 Owner；不得代寄 |
| T-07 | Streamlit 條款與部署研究（#4） | L-A08 | REVIEW | `ARCHITECTURE.md` 第 3、5 節（由 L-A04 落檔） | — | 附原文出處 |
| T-09 | S0 稽核後續（#6），秘密樣式優先 | L-A04 | READY | `tools/`、`tests/`、`.github/` | 資料入庫前完成 P2 | 負向測試＋L-A07 |
| T-10 | S2 歷史資料（#9） | L-A02 | LEASED | `src/lotto_studio/data/`、`scripts/`、`tests/unit/test_data_*`、`/data/`（僅限權利已確認） | 不阻塞 T-11 | 日期、筆數、缺期、阻塞；L-A07 |
| T-11 | S3a 選號引擎（#10） | L-A05 | LEASED | `src/lotto_studio/domain/`、`engine/`、`tests/unit/test_engine_*`、相依宣告檔 | T-04 併入 `next` | 性質測試＋L-A07 |

原 T-05 併入 T-10。S3b 待 SPEC 第 8 節 G-DATA，啟動前向 L-A00 核對 Q11（單一來源）裁示內容；S4 待引擎介面驗收。

## 發布前置（只擋進 `main`，不擋開發，D-021）
L-A00 對 SPEC 八項全文驗收（D-022）；L-A00 對治理文件 ACK；Owner 確認 CONSTITUTION；`main`／`next` 分支保護（Owner 設定）。

## Agent 啟用
| 角色 | 狀態 |
|---|---|
| L-A01、L-A08 | 啟用（子代理） |
| L-A02 | 啟用（獨立會話） |
| L-A04 | 啟用（工程主會話） |
| L-A05 | 待 T-04 併入即啟動 |
| L-A07 | 按需啟用（稽核時） |
| L-A00 | 裁示由 Owner 轉達；GitHub 通道 NOT VERIFIED |

原生 Agent Teams 實測不可用，改用跨會話訊息與子代理；不阻塞施工。

## 自主續工
事件驅動：PR 事件、跨會話訊息、Issue 指示喚醒後，依 [GOVERNANCE](GOVERNANCE.md) 第 6 節恢復，取第一個可做的 `READY`。額度中斷後的自動恢復未核證。

## 下一步
T-04 併入 → 啟動 T-11；收 T-10、T-07 回報後整合。
