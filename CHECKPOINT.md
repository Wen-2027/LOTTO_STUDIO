# CHECKPOINT｜唯一交接入口

更新：2026-12-24 UTC。階段：**S1 規格**（[BLUEPRINT](BLUEPRINT.md)）。產品程式 0、部署 0。

## 基準
`main`＝7667446（初始 commit）。`next` 由 `main` 建立。最新 SHA 以 git 為準。

## 任務池（唯一）
| ID | 任務 | 角色 | 狀態 | 可寫路徑 | 依賴／解除條件 | 驗收 |
|---|---|---|---|---|---|---|
| T-01 | 治理初始化併入 `next` | L-A04 | DONE（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/2#issuecomment-8013582151)） | 根目錄文件、`tools/`、`tests/`、`.github/`、`.claude/` | L-A07 複核 PASS | CI＋指定 SHA 稽核 |
| T-02 | L-A00 雙向通訊核證 | L-A00 | BLOCKED | Issue #1 | 回覆 ACK `LS-7Q4M` | 回覆含讀到的 SHA |
| T-03 | `main`／`next` 分支保護 | Owner | BLOCKED | GitHub 設定 | 須 Owner 操作 | API 顯示 protected |
| T-04 | SPEC、UI_UX 候選版 | L-A04 | REVIEW | `SPEC.md`、`UI_UX.md` | L-A07 稽核、L-A00 稽核 | Owner 確認八項 |
| T-05 | 資料集索引查證（年度、下載主機、授權範圍） | L-A02 | BLOCKED | `ARCHITECTURE.md` 第 4 節 | 放行 `gaze.nta.gov.tw` | 列出主機與年度，不下載開獎檔 |
| T-06 | 台彩／國庫署再利用詢問稿 | L-A02 | READY | 工作 Issue | — | 草稿交 Owner；不得代寄 |
| T-07 | Streamlit 條款與預覽 APP 查證 | L-A08 | READY | `ARCHITECTURE.md` 第 3、5 節 | 條款頁須可讀 | 附原文出處 |
| T-08 | L-A00 補驗治理、Owner 確認 CONSTITUTION | L-A00、Owner | BLOCKED | Issue #1 | T-01、T-02 | 簽核留言；進 `main` 前必備 |

產品施工任務在 T-04 完成且 Owner 確認前**不得建立**。

## Agent 啟用
| 角色 | 狀態 |
|---|---|
| L-A04 | 啟用（工程主會話） |
| L-A07 | 按需啟用（稽核時） |
| L-A00 | GitHub 通道 NOT VERIFIED（裁示由 Owner 轉達） |
| 其他 | 未啟用，依 [AGENT_ASSIGNMENT](AGENT_ASSIGNMENT.md) 時機啟用 |

通訊實測（2026-12-23）：跨會話 L-A04↔L-A07 通過；會話內具名子代理互傳通過。原生 Agent Teams 建團、teammate、共用清單、自領 FAIL；額度中斷與容器重啟 NOT VERIFIED。證據在 Issue #1。

## 自主續工
事件驅動：PR 事件、跨會話訊息、Issue 指示喚醒工作階段後，依 [GOVERNANCE](GOVERNANCE.md) 第 6 節恢復，取第一個可做的 `READY`。
定時巡檢未啟用（S2 前無足夠工作，避免耗用額度）。額度中斷後的自動恢復未核證。

## 下一步
L-A00 稽核與 Owner 確認 SPEC；通過後建立 S2（L-A02）與 S3a（L-A05）任務並同步施工。
