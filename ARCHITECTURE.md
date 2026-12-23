# ARCHITECTURE｜架構、選型與部署

> 狀態：工程草案，介面細節待 [SPEC](SPEC.md)。

## 1. 模組
依賴單向：`app → engine / backtest / stats → data → domain`。UI 不含業務邏輯。
套件根 `src/lotto_studio/`，施工時建立；`data/` 不入庫。

## 2. 技術選型（免費開源，加入依賴前覆核授權）
Python 3.12（Community Cloud 預設）、Streamlit、NumPy、pandas、pydantic／pandera、httpx＋tenacity、pytest＋hypothesis、ruff、pyright。
求解先用 NumPy 分塊窮舉＋回溯，不足時評估 OR-Tools CP-SAT。
空間大小：C(49,6)=13,983,816；C(38,6)=2,760,681（第二區另乘 8）。
雲端記憶體下限僅 690MB，大樂透窮舉（uint8 約 84MB，另加遮罩）須分塊並實測。

## 3. 雲端部署：Streamlit Community Cloud
官方文件實讀（[streamlit/docs](https://github.com/streamlit/docs) commit c370087，限制值標示為 2024-02，隨時可能變動）：

| 項目 | 內容 |
|---|---|
| 資源 | CPU 0.078–2 核；記憶體 690MB–2.7GB；儲存上限 50GB |
| 休眠 | 12 小時無流量即休眠，訪客可喚醒；喚醒耗時未驗證 |
| 存取 | 公開庫部署的 APP 預設公開，可改為指定檢視者；同時僅能有 1 個私人 APP |
| 多 APP | 同一 repo 可部署多個 APP，部署時選分支、入口檔、子網域 |
| Python | 預設 3.12，可選仍受安全維護的版本 |
| 權限 | 部署者需具 repo 管理權限 |

設計規則：
- 正式版部署自 `main`。預覽版部署自 `next`（不同子網域）**文件上可行、尚未實測**，列 S5 驗收項。
- 本機檔案與 SQLite 一律視為暫存，不承諾保存。
- 個人選號只放 `st.session_state`，以下載／匯入保存；不得進 `st.cache_data`（預設跨使用者共用）、不寫伺服器檔案、不寫 GitHub。
- 不依賴 APP 內常駐排程。

## 4. 資料來源與權利
| 來源 | 讀取 | 保存 | 分析 | 公開再散布 |
|---|---|---|---|---|
| [data.gov.tw 72921](https://data.gov.tw/dataset/72921)（財政部國庫署） | 可 | 可 | 可 | 可，須顯名（[政府資料開放授權條款第1版](https://data.gov.tw/license)） |
| [台彩官網](https://www.taiwanlottery.com) | 可瀏覽 | 未授權 | 未明文 | 不可（除非書面同意） |

依據：資料集頁、授權頁、台彩隱私權政策頁已實讀（2026-12-23）。
**未確認**：72921 看似「下載連結索引」，連結指向的開獎檔是否同受開放授權、涵蓋年度、更新是否及時（頁面寫不定期）。
下一步需放行 `gaze.nta.gov.tw` 讀索引。確認前任何開獎資料不入庫。台彩歷史頁曾回 403，不繞過。

更新排程候選：GitHub Actions（公開庫標準 runner 免費）。以下僅搜尋摘要：排程可能延遲或遺漏、公開庫 60 天無活動會停用、`GITHUB_TOKEN` 的 push 不觸發其他 workflow。權利未確認前不建排程。

## 5. 未驗證
Streamlit 服務條款、樂透內容適用性、資料所在地、喚醒耗時、手機實機表現。
