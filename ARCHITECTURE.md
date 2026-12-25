# ARCHITECTURE｜架構、選型與部署

> 狀態：工程草案，介面契約見 [SPEC](SPEC.md) v1.3。

## 1. 模組
依賴單向：`ui → engine / backtest / stats → data → domain`；另 `backtest → engine`。UI 不含業務邏輯。
套件根 `src/lotto_studio/`；`data/` 不入庫。

| 模組 | `next` 現況（2026-12-24）與 v1.3 差額 |
|---|---|
| engine、domain | v1.2 範圍已實作；v1.3 為 engine-3；精修定界修正後 `rng_version` 為 engine-4（T-71） |
| ui | 選號頁等 v1.2 範圍已實作；v1.3 項目見 [UI_UX](UI_UX.md) |
| data（含 `scripts/data_cli.py`） | 含 `single_source`、衝突隔離、版本化開獎日程（登記表空白）與區段切分（SPEC 第 8 節）；索引已解析，未以真實開獎檔驗證 |
| stats | 主號統計與特別號／第二區統計（SPEC 4.1）純函式已實作；主號統計未接 UI |
| backtest | 走步與隨機對照純函式已實作；未以真實資料回測、未接 UI |

目前鎖定相依見 [requirements.txt](requirements.txt)。

### engine-3 設計要點（SPEC 第 5 節）
- 節點與時間預算整次請求共用，含全部放寬步與部分解搜尋。
- 單次請求內按條件快取通過位元圖（`np.packbits`），放寬一步只重算變動的條件；快取隨請求結束釋放（回測策略另持有僅含與歷史無關條件的通過遮罩，隨策略實例釋放，T-64），記憶體有界。大樂透每條件約 ⌈13,983,816／8⌉=1,747,977 位元組，13 項篩選約 22.7 MB（算術估計，未實測）。
- S01 依鄰號數與原號數兩類分桶加權。
- 驗證器獨立實作，自行判定暫停條件是否確實缺資料。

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
| 資料位置 | 美國 |

服務條款（[Terms of Use](https://streamlit.io/terms-of-use) 2025-11 版、[Community Guidelines](https://streamlit.io/community-guidelines)，2026-12-24 實讀；非法律意見）：兩頁未見賭博、樂透條款。部署限制：
- 帳號持有人須滿 18 歲。
- 上傳內容授權平台廣泛使用（含再授權），且使用者須擁有授權所需權利 → 官方開獎資料不得入庫或部署。
- 禁以自動化程式存取服務 → 不做防休眠定時請求。
- 平台得以任何理由移除內容（法律、安全、聲譽風險並得終止帳號）→ 保留備援。
- 不處理金融、健康、生物辨識等資料（不加投注金額或花費紀錄）；處理個資時限個人及非商業用途。公開 APP 任何人可看。
- 守則禁違法或誤導、詐欺內容 → 不得有預測或提高中獎率的宣稱。
- 未讀：條款指向的 Snowflake 隱私聲明。
免費備援（未實測）：stlite＋GitHub Pages，或 stlite＋Hugging Face Static Space。

設計規則：
- 依賴檔為根目錄 `requirements.txt` 並鎖版本；只放 `pyproject.toml` 會被當 Poetry 處理。
- Beta 為內部里程碑，不公開部署（D-041，取代 D-034 之部署時點）；正式版通過發布 Gate 後才由 Owner 部署。
- 本機私人資料：僅在設定 `LOTTO_STUDIO_DATA_DIR` 且伺服器位址為本機時讀取（D-042；擋不住反向代理或通訊埠轉發）。
- 正式版優先候選：Streamlit 私人 APP＋NAS 永久儲存，保留手機與外出使用（D-044）；第三方雲端處理權利未確認前不傳輸任何歷史資料。
- Tailscale 僅為備用研究方案，未經裁示不得安裝或啟用（D-044）。
- 工程容器不保存真實開獎資料；真實資料匯入與驗收在 Owner 私人電腦或 NAS 執行（D-044）。
- 正式版部署自 `main`。預覽版部署自 `next`（不同子網域）**文件上可行、尚未實測**，列 S5 驗收項。
- 本機檔案與 SQLite 一律視為暫存，不承諾保存。
- 個人選號只放 `st.session_state`，以下載／匯入保存；不得進 `st.cache_data`（預設跨使用者共用）、不寫伺服器檔案、不寫 GitHub。
- 不依賴 APP 內常駐排程。

## 4. 資料來源與權利
| 來源 | 讀取 | 保存 | 分析 | 公開再散布 |
|---|---|---|---|---|
| [data.gov.tw 72921](https://data.gov.tw/dataset/72921) 資料集（財政部國庫署） | 可 | 可 | 可 | 可，須顯名（[政府資料開放授權條款第1版](https://data.gov.tw/license)） |
| 資料集連結的年度開獎檔（`cdn.taiwanlottery.com.tw`） | 私人下載：D-031 有條件接受 | 僅私人：D-031 有條件接受 | 僅私人：D-031 有條件接受 | 不得（未確認） |
| [台彩官網](https://www.taiwanlottery.com) | 可瀏覽 | 未授權 | 未明文 | 不可（除非書面同意） |

依據：資料集頁、授權頁、台彩隱私權政策頁已實讀（2026-12-23）；72921 標示政府資料開放授權條款第1版、免費、CSV、提供 OAS API 說明，經 L-A00 確認（[D-027](DECISION_LOG.md)）。
- 國庫署回覆：[建議案 136623](https://data.gov.tw/suggests/136623)（2022-12-05）指明開獎資料可由 72921 下載；[建議案 38702](https://data.gov.tw/suggests/38702)（2016-11-11）指開兌獎屬發行機構業務。
- 資料集本身的開放授權與外部連結檔案的授權分開認定。連結檔為 20 個年度 ZIP（民國 96～115）；授權條款未提及外部檔案，不能由 72921 授權推定。**未確認**：台彩網站使用條款、再散布權利、ZIP 內容與格式、更新是否及時。
- 2026-12-24 連 `gaze.nta.gov.tw`：本雲端環境 TLS 交握被重置、GitHub runner 連線逾時，原因未核實。不繞過。
- 本檔撰寫時真實資料 0 筆（最新狀態見 [CHECKPOINT](CHECKPOINT.md)）。外部檔案權利確認前不入庫。台彩歷史頁曾回 403，不繞過。
- 取得途徑（D-027）：L-A02 查證平台搜尋入口、AI-Ready Data 資源、API／M2M 與資料集清單下載、其他官方資料集與合法端點；檔案授權及可達性確認後自動下載、驗證、保存。Owner 手動下載不是唯一解除條件；不新增付費服務。連結主機經 Owner 放行（[D-028](DECISION_LOG.md)）。本機下載、保存、分析之權利為 L-A04 依國庫署「可供下載應用」回覆所作**推定**（D-029），經 L-A00 有條件接受（[D-031](DECISION_LOG.md)）：限私人下載、保存、驗證、分析，授權未完全核實。再散布另須書面依據（[詢問稿](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8019868453)未寄）。

匯入流程：索引解析與主機分類 → 取得開獎檔（下載器只准 `data.gov.tw`、`gaze.nta.gov.tw`，及 `cdn.taiwanlottery.com.tw` 的 robots.txt 與年度 ZIP 路徑；`years` 先查 robots；`import` 讀本機檔）→ 正規化驗證 → 冪等增量合併（衝突期別隔離）→ 存原始檔雜湊清單與正規檔。

更新排程（D-035、D-049，SPEC 8.5；NAS 版已實作、未實機驗收，雲端版未實作）：優先 GitHub Actions，`schedule` 可設 `timezone: "Asia/Taipei"`（[範例](https://github.com/github/docs/blob/main/data/reusables/repositories/actions-scheduled-workflow-example.md)，2026-12-24 實讀），另加 `workflow_dispatch` 供手動更新與補抓。
- 雲端啟用前置：①資料保存位置與第三方雲端處理權利 ②來源更新及時性實測 ③workflow 併入 `main`。開獎時間採 Owner 固定設定（D-049），官方出處核實另行保留、不擋排程。
- 保存位置（正式版前裁示）：公開庫不得保存開獎資料（D-031）。候選（私有庫方案涉第三方雲端與部署，現行 D-031 紀錄不涵蓋，須 L-A00 裁示，見 [#39](https://github.com/Wen-2027/LOTTO_STUDIO/issues/39)）：私有庫保存並執行（GitHub Free 每月含 $12 額度，約 2,000 分鐘 Linux；無付款方式時用盡即停，不扣款）；或取得再散布書面同意後公開保存；或只在本機執行。
- 公開 APP 顯示開獎號碼屬散布，未取得同意前不得顯示，即使資料已自動更新。以下出自 GitHub 官方文件原始碼（L-A08 於 2026-12-24 實讀）：
- 公開庫標準 runner 免費（[billing](https://github.com/github/docs/blob/4810584f/content/billing/concepts/product-billing/github-actions.md)）。
- 排程只跑預設分支（目前 `main`）；公開庫 60 天無活動自動停用（[events](https://github.com/github/docs/blob/4810584f/content/actions/reference/workflows-and-actions/events-that-trigger-workflows.md)）。
- 高負載時可能延遲或丟棄（[schedule-delay](https://github.com/github/docs/blob/4810584f/data/reusables/actions/schedule-delay.md)）。
- `GITHUB_TOKEN` 產生的事件原則上不觸發其他 workflow，有例外（[do-not-trigger](https://github.com/github/docs/blob/4810584f/data/reusables/actions/actions-do-not-trigger-workflows.md)）。

## 5. 未驗證
- 部署：Snowflake 隱私聲明、`next` 預覽 APP、喚醒耗時、手機實機表現、stlite 相容性。
- 引擎：雲端實機時間與記憶體（含整次請求 30 秒預算是否足夠）、以真實歷史執行 S06／S07／S13、真實高緊度條件下回溯最壞時間。
- 資料：第 4 節未確認項、真實開獎檔解析、真實下載成功路徑、`gaze.nta.gov.tw` 連線失敗原因、停開／延期之官方明示紀錄、113 年起獎級規則原文。
