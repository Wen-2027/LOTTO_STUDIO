# BLUEPRINT｜階段與依賴

| 階段 | 內容 | 依賴 | 驗收 |
|---|---|---|---|
| S0 | 寫入能力、通訊中心、治理初始化、分支 Gate | — | 本階段 PR 經 L-A07 PASS 併入 `next` |
| S1 | 正式 SPEC 與 UI_UX | L-A00、Owner | Q1～Q11 裁示（[D-025](DECISION_LOG.md)）＋L-A07 PASS 併入 `next`（[D-022](DECISION_LOG.md)）；L-A00 驗收列進 `main` 前置 |
| S2 | 資料權利查證與取得管線 | S1；權利結論 | 期別唯一、缺期明列、可重現、來源顯名 |
| S3a | 選號引擎 | S1 | 不變量測試全過、無解與部分結果正確回報 |
| S3b | 統計與回測 | S2 | 洩漏測試通過、有隨機基準對照 |
| S4 | Streamlit UI | S3 | 手機寬度可操作、含免責聲明 |
| S5 | Streamlit Community Cloud 部署 | S4 | 雲端實測、休眠喚醒與回復驗證 |
| S6 | 整體稽核與發布 | 全部 | G-REL 通過 |

進度（2026-12-24）：S3a 引擎與 S4 選號頁的 v1.2 範圍已併入 `next`。[SPEC](SPEC.md) v1.3 差額修復依序涵蓋文件、引擎、UI，新版預設可行性由 T-20 實測，T-19 依裁示原文獨立驗收。即時狀態以 [CHECKPOINT](CHECKPOINT.md) 為準。

SPEC Gate（D-022）通過後，S2 與 S3a 同步施工；資料權利查證不阻塞 S3a 與差額修復（[D-027](DECISION_LOG.md)）。特別號／第二區統計（SPEC 4.1）為純函式，可先於資料施工。S3b 於 SPEC 第 8 節 G-DATA 通過後啟動，以已驗證連續區段為單位；獎級回測另需版本化官方獎級規則。S4 依已驗收的介面契約接線。雲端部署研究可提前（[D-017](DECISION_LOG.md)）。
