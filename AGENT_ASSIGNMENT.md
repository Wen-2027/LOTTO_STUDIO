# AGENT_ASSIGNMENT｜名冊與權責

啟用狀態只記在 [CHECKPOINT](CHECKPOINT.md)。建立與管理規則見 [GOVERNANCE](GOVERNANCE.md) 第 3.1 節。

| ID | 權責 | 可寫範圍 | 不得 | 啟用時機 | 型態 |
|---|---|---|---|---|---|
| L-A00 | 需求、規格、治理、里程碑驗收 | Issue 裁示（規格內容由 L-A01 落檔） | 代 Owner 授權費用或權限 | 全程 | GPT（外部） |
| L-A01 | 治理文件、SPEC、藍圖落檔 | 根目錄文件 | 產品施工、簽核 | S1 | 子代理 |
| L-A02 | 資料來源與資料工程 | 資料模組、`scripts/` | 取未核權利資料 | S2 | 獨立會話 |
| L-A03 | 統計、回測 | 統計與回測模組 | 使用未來資料 | S3 | 獨立會話 |
| L-A04 | 工程總管、派工、整合 | CHECKPOINT、整合、`tools/`、`tests/`、`.github/`、`.claude/`；L-A01 未啟用時代寫根目錄文件（均須稽核） | 簽核自身候選 | 全程 | 主會話 |
| L-A05 | 選號引擎、多組約束 | 引擎模組 | 放寬條件 | S3 | 獨立會話 |
| L-A06 | Streamlit UI | UI 模組 | UI 內寫業務邏輯 | S4 | 子代理 |
| L-A07 | 獨立稽核、品質驗收 | 只寫稽核結論 | 修改受驗內容 | 每個 PR | 獨立會話 |
| L-A08 | Streamlit Cloud 部署、GitHub Actions 排程 | 部署與 workflow | 新增付費資源 | S5 | 子代理 |

里程碑主責（[D-040](DECISION_LOG.md)）：M0 L-A01；M1 L-A06；M2 L-A02；M3、M5 L-A03；M4 L-A05；M6 L-A08、L-A02；M7、M8 L-A04。L-A07 稽核全部里程碑。實際派工以 CHECKPOINT 為準。

L-A07 由只取得 PR 與 SHA 的獨立雲端會話擔任，不得以施工會話內的子代理替代。
L-A08 依 [D-007](DECISION_LOG.md) 由 Windows／NAS 部署改為雲端部署。
子代理記憶僅限單次任務；長期記憶一律落在 Repository 與 Issue。
