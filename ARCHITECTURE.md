# ARCHITECTURE｜架構、選型與部署

> 狀態：工程草案，介面契約見 [SPEC](SPEC.md) v1.3。

## 1. 模組
依賴單向：`ui → engine / backtest / stats → data → domain`；另 `backtest → engine`。UI 不含業務邏輯。
套件根 `src/lotto_studio/`；`data/` 不入庫。

| 模組 | `next` 現況（2026-12-26 更新，即時狀態見 [CHECKPOINT](CHECKPOINT.md)） |
|---|---|
| engine、domain | v1.2 範圍已實作；v1.3 為 engine-3；精修定界修正後 `rng_version` 為 engine-4（T-71） |
| ui | 五頁 UI V2 已實作（[UI_UX](UI_UX.md)），本機驗收 [PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/120#issuecomment-8070432379)；雲端與實體手機未驗 |
| data（含 `scripts/data_cli.py`） | 含 `single_source`、衝突隔離、版本化開獎日程（登記表空白）與區段切分（SPEC 第 8 節）；真實開獎檔驗收 [PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8058060501) |
| stats | 主號統計與特別號／第二區統計（SPEC 4.1）純函式已實作，並已接上歷史統計頁 |
| backtest | 走步與隨機對照純函式已實作，真實資料驗收 [PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8058060501)（D-089 前）；隨機票券基準改為精確組合計算（不抽樣、不模擬開獎，推導見 `backtest/baseline.py`），以真實資料核證完成前仍為發布阻塞（SPEC 6.2）；頁面見 UI_UX |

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
官方文件實讀（[streamlit/docs](https://github.com/streamlit/docs) commit c370087，限制值標示為 2024-02，隨時可能變動；L-A04 於 2026-12-25 依 `add_repo` 允許途徑重讀，下表各項相符，初讀經過見 [G-1](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8056447529)）：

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
- 上傳內容授權平台廣泛使用（含再授權，6.2），且使用者須擁有授權所需權利（6.3） → 開獎資料不得入公開庫或隨程式部署；私人雲端處理依第 4 節，這兩條是主要殘餘風險（E-4 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8056530499)：「無具體衝突」只繫於「逐期事實非著作」推論，且當時未納入台彩聲明（第 4 節）；Owner 已知此風險並有條件授權，D-068）。
- 禁以自動化程式存取服務 → 不做防休眠定時請求。
- 平台得以任何理由移除內容（法律、安全、聲譽風險並得終止帳號）→ 保留備援。
- 不處理金融、健康、生物辨識等資料（不加投注金額或花費紀錄）；處理個資時限個人及非商業用途。公開 APP 任何人可看。
- 守則禁違法或誤導、詐欺內容 → 不得有預測或提高中獎率的宣稱。
- 未讀：條款指向的 Snowflake 隱私聲明。
免費備援（未實測）：stlite＋GitHub Pages，或 stlite＋Hugging Face Static Space。

設計規則：
- 依賴檔為根目錄 `requirements.txt` 並鎖版本；只放 `pyproject.toml` 會被當 Poetry 處理。
- Beta 為內部里程碑，不公開部署（D-041）；正式版通過發布 Gate 後才由 Owner 部署。
- 本機私人資料：僅在設定 `LOTTO_STUDIO_DATA_DIR` 且伺服器位址為本機時讀取（D-042；擋不住反向代理或通訊埠轉發）。
- 正式版為 Streamlit Community Cloud，不做 NAS 私人完整版分軌；NAS 作私人儲存、自動更新與內部驗收（D-051）。保留手機與外出使用（D-044）；第 4 節雲端條件（D-068）未達成前不傳輸任何歷史資料。
- Tailscale 僅為備用研究方案，未經裁示不得安裝或啟用（D-044）。
- 工程容器不保存真實開獎資料；真實資料匯入與驗收在 Owner 私人電腦或 NAS 執行（D-044）。容器內只做空資料狀態檢查與不需任何假資料、模擬資料的核證，不替代真實資料驗收；含虛構輸入的既有測試原樣保存、停止執行、列「未驗」（SPEC「資料真實性」；[D-086](DECISION_LOG.md)、[D-089](DECISION_LOG.md)）。
- 正式版部署自 `main`。
- 本機檔案與 SQLite 一律視為暫存，不承諾保存。
- 個人選號只放 `st.session_state`，以下載／匯入保存；不得進 `st.cache_data`（預設跨使用者共用）、不寫伺服器檔案、不寫 GitHub。
- 不依賴 APP 內常駐排程。

## 4. 資料來源與權利
| 來源 | 讀取 | 保存 | 分析 | 公開再散布 |
|---|---|---|---|---|
| [data.gov.tw 72921](https://data.gov.tw/dataset/72921) 資料集（財政部國庫署） | 可 | 可 | 可 | 可，須顯名（[政府資料開放授權條款第1版](https://data.gov.tw/license)） |
| 資料集連結的年度開獎檔（`cdn.taiwanlottery.com.tw`） | 私人下載：D-031 有條件接受（須遵守 `robots.txt`，讀不到即停止） | 僅私人（D-031） | 僅私人（D-031） | 禁止（無法確認） |
| 發行機構每日結果頁（`lotto.ctbcbank.com/result_all.htm`；已啟用程式，NAS 尚未升級到此版） | 附條件可（[L-A07 核證](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8084552090)；先讀 `robots.txt`） | 僅私人；只取期別、日期、號碼 | 僅私人 | 禁止；開獎事實可加密傳至私人庫，核證前不使用 |
| [台彩官網](https://www.taiwanlottery.com)網頁、素材與標誌 | 人工瀏覽 | 不取用 | 不取用 | 禁止 |

依據：資料集頁、授權頁、台彩隱私權政策頁已實讀（2026-12-23）；72921 標示政府資料開放授權條款第1版、免費（[D-027](DECISION_LOG.md)）。[D-058](DECISION_LOG.md) 查證（2026-12-25，整體評等「部分」，[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8055839858)，非法律意見）：
- 適用條款第1版的資料無須另向機關取得書面授權；不以個別書面回函作為發布前置。
- 資料集檔案與國庫署 API（規格及 115 年實際回應由 Owner 於 2026-12-25 取得，[#63](https://github.com/Wen-2027/LOTTO_STUDIO/issues/63)）只含年度下載連結，不含號碼；API 的 `gameType` 實際為發行銀行名稱，不得用於遊戲分類。連結的 20 個年度 ZIP（民國 96～115）是否在條款內評等「部分」：支持者為國庫署 2026-05-25 回覆稱開獎資料「可供下載應用」、資料集作用即提供連結；反對者為檔案在發行機構網域、查無機關擁有權利或取得再授權的證據、條款未提外部連結、回覆未提授權。
- 台灣彩券網站條款（[隱私權保護政策](https://www.taiwanlottery.com/policy/privacy_policy/)，2026-12-23、12-25 各實讀一次，引用文字相同，僅 12-25 存有頁面雜湊；政策頁的連結中未見獨立使用條款頁，未全站查證）：「本公司對本網站內容保留一切法律權利，非經授權使用或同意，本網站資料均不得以任何形式、利用任何方式予以重製、轉載。」客體是「本網站資料」；本專案不自該網站取號，CDN 年度檔是否屬之，條文未定義。逐項適用分析見[核證稿](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8065113269)（[L-A07](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8065155865)：原文屬實；私人下載不需暫停；雲端傳輸屬 Owner 風險裁決，已由 D-069 裁定第一階段）。
- 授權條款一（五）明文容納「不受著作權法保護之純粹紀錄」，比照開放資料規定（須顯名）；但明文排除「授與權利」的規定（不是許可），且限「隨同開放資料一併提供」者，外部連結檔是否屬之未明。72921 的名稱、說明與關鍵字列出各期獎號、大樂透、威力彩。支持開獎事實的利用，不等於年度檔整體已授權。
- 分開判斷：403 與 `robots.txt` 只決定能否以程式讀取；著作權決定號碼能否利用；網站聲明決定有無契約限制。不得互相推論。
- 逐期事實（期別、日期、號碼）的私人利用，著作權面評等充分（推論）。公開顯示、公開庫保存、再散布無法確認，維持禁止；如要開放須另有書面依據並上呈（D2）。
- 私人第三方雲端處理為有條件建議（條件見 SPEC 8.4）；Owner 已有條件授權（D-068）並分階段（D-069、D-070）：先到私人 GitHub 庫；Streamlit 讀取真實資料的使用依據已核證（[核證稿](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8065404388)、[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8065457168)：未見具體、無法排除的權利衝突；台彩聲明難認對本專案成立契約，屬推論），待權限與安全核證後啟用。核證完成前不傳輸。
- 國庫署另有回覆：[建議案 136623](https://data.gov.tw/suggests/136623)（指明可由 72921 下載）、[建議案 38702](https://data.gov.tw/suggests/38702)（開兌獎屬發行機構業務）。
- 自動存取與授權分開認定：年度 ZIP 的程式私人下載依 D-031 有條件接受（先讀 `robots.txt`，拒絕或讀不到即停止，遵守 Crawl-delay）；台彩主站未表示許可，不自動讀取。開獎後 4 小時能否取得最新期**未驗**（CDN `robots.txt` 於工程環境持續 503，年度檔更新時效未知）。人工下載後 `import` 一律可用。工程環境連 `gaze.nta.gov.tw` 於 2026-12-24、25 皆被重置，原因未核實，Owner 的瀏覽器可取得；台彩歷史頁曾回 403。一律不繞過。
- 取得途徑研究（D-027）：平台搜尋入口、API／M2M、資料集清單下載與其他合法端點；不新增付費服務。連結主機經 Owner 放行（[D-028](DECISION_LOG.md)），不等於網站許可自動讀取。
- 資料筆數只見 [CHECKPOINT](CHECKPOINT.md)。

匯入流程：索引解析與主機分類（平台索引是快照；新年度尚未列入時，先讀 robots 再向國庫署 API `restful/D423F` 查該年度連結，查不到不影響既有年度）→ 取得開獎檔（下載器只准 `data.gov.tw`、`gaze.nta.gov.tw`，及 `cdn.taiwanlottery.com.tw` 的 robots.txt 與年度 ZIP 路徑、`lotto.ctbcbank.com` 的 robots.txt 與結果頁；`years` 先查 robots；`import` 讀本機檔）→ 正規化驗證 → 冪等增量合併（衝突期別隔離）→ 存原始檔雜湊清單與正規檔。

每日來源（T-31，`data/daily.py`，開關為 `quality.SOURCES` 的 `download_confirmed`；已啟用程式，NAS 尚未升級到此版）：讀結果頁 → 字樣檢查 → 嚴格解析（整頁通過或整頁不採用）→ 依開獎日程與已存資料核對 → 存於 `daily/draws_*.csv`，不寫入 `observations/`；每次讀取資料時與年度檔逐期核對，不符者只標記每日來源那一列、不採用，年度檔與發布不受影響。執行紀錄在 `daily_log.jsonl`（含主機與頁面 `Last-Modified` 時間；讀取次數以此為準，容器重啟不重算），停止標記在 `daily_stop.json`，紀錄的 `stopped` 同樣有效；快照包含資料與紀錄。原始頁只存 NAS 的 `raw/`。加密資料包可另含 `daily/draws_L.csv`、`daily/draws_P.csv`（`data/publish.py`）：來源、格式或大小不符時只略過該檔，並以固定代碼把原因寫入已簽章的清單；原始頁及其來源紀錄、執行紀錄與停止原因不傳。APP 以同一程式核對與顯示。

更新排程（D-035、D-049，SPEC 8.5；NAS 版已實機安裝，定時取得新期別未驗，T-31）：資料取得、加密與發布由 NAS 負責（D-063）。下列 GitHub Actions 事實保留備查：`schedule` 可設 `timezone: "Asia/Taipei"`（[範例](https://github.com/github/docs/blob/4810584f/data/reusables/repositories/actions-scheduled-workflow-example.md)，2026-12-25 重讀）。
- 雲端啟用前置：①私人資料庫、權杖、金鑰，以及 L-A07 對權限、資料範圍、來源使用條件與安全的核證（Owner 授權見 D-068） ②來源自動存取依據與更新及時性實測。開獎時間採 Owner 固定設定（D-049），官方出處核實另行保留、不擋排程。
- 保存位置：公開庫不得保存開獎資料（D-031）。雲端保存端為只存密文的獨立私人 GitHub 庫（D-063，[#90](https://github.com/Wen-2027/LOTTO_STUDIO/issues/90)）；放行清單依檔案分開：年度觀測檔只准官方年度檔的兩個來源 ID（D-068），每日資料檔只准 `ctbc:result-page`，L-A07 核證完成前不傳輸。
- 免憑證部署（[D-097](DECISION_LOG.md)；未啟用）：`publish` 在寫完加密資料包後，把同一批已檢查資料以「公鑰＋簽章明文」寫入隔離帳號的私人部署庫（`deploy/cloud/`）；APP 由 `ui/deploy_data.py` 讀部署內檔案，零秘密。啟用後取代下列瀏覽器直讀。
- 雲端讀取（T-81、[D-081](DECISION_LOG.md)，SPEC 8.5；未啟用）：APP 設定只有非秘密值：`LOTTO_STUDIO_BUNDLE_REPO`、`LOTTO_STUDIO_BUNDLE_MIN_TIME`、`LOTTO_STUDIO_BUNDLE_VERIFY_KEY`（公鑰）；環境中若出現讀取權杖或金鑰即拒絕啟用。
  - 瀏覽器（自訂元件，不載入第三方指令碼）：唯讀權杖與不可匯出、只能解密的 AES 金鑰存於該裝置；只向 `api.github.com` 取密文、不跟隨轉址，約 10 分鐘以 ETag 重驗；儲存區只放密文，斷線沿用至多 24 小時。設定時先讀取成功，再送一個必定失敗的建立分支請求（不存在的提交）；探測證明可寫入（201 或 422）就不保存；明確的權限不足（403 指定訊息或 404）視為唯讀；其他結果（含連線錯誤）仍保存，畫面註明「唯讀未能由探測確認」（[D-082](DECISION_LOG.md)）；讀取失敗不保存；真實 GitHub 未驗。登出先記標記再清除，清除失敗也不再自動載入。
  - 伺服器：只收「簽章＋明文」。先限大小，再以公鑰驗 Ed25519 簽章，通過才解析、推進行程內最低時間並放進該工作階段；瀏覽器回報的時間與狀態只供顯示。簽章私鑰由資料包金鑰以 HKDF 衍生，NAS 不多存秘密，故只證明「金鑰持有者產生」而非「來自 NAS」；原始金鑰與種子在 APP 端不保存，瀏覽器匯入金鑰後無法再推出。APP 只收簽章的第 4 版資料包；第 3 版只供持有金鑰的工具還原，只含兩個年度觀測檔。
  - 殘餘風險：頁面指令碼由平台送出，技術上可讀取瀏覽器內的權杖；瀏覽器把權杖與金鑰寫在使用者設定檔內、未另加密（網頁程式匯不出金鑰，但讀得到該裝置檔案者拿得到，Chromium 實測）；重啟後的回放風險見 SPEC 8.5。
- 雲端寫入（T-81）：NAS 以 `data_cli.py publish --github` 寫入，僅接受 `publish()` 的產物，且只寫入回報 `private=true` 的庫、拒絕公開程式庫；明文成員與更新紀錄未變即不重送；資料包另含最近一次更新的時間與結果代碼（[D-074](DECISION_LOG.md)），不含錯誤內文（[NAS 說明](deploy/nas/README.md)）。
- 公開 APP 顯示開獎號碼屬散布，維持禁止（D-031、D-058），即使資料已自動更新。以下出自 GitHub 官方文件原始碼 commit 4810584（L-A04 於 2026-12-25 依 `add_repo` 允許途徑重讀確認；初讀經過見 [G-1](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8056447529)）：
- 公開庫標準 runner 免費（[billing](https://github.com/github/docs/blob/4810584f/content/billing/concepts/product-billing/github-actions.md)）。
- 排程只跑預設分支（目前 `main`）；公開庫 60 天無活動自動停用（[events](https://github.com/github/docs/blob/4810584f/content/actions/reference/workflows-and-actions/events-that-trigger-workflows.md)）。
- 高負載時可能延遲或丟棄（[schedule-delay](https://github.com/github/docs/blob/4810584f/data/reusables/actions/schedule-delay.md)）。
- `GITHUB_TOKEN` 產生的事件原則上不觸發其他 workflow，有例外（[do-not-trigger](https://github.com/github/docs/blob/4810584f/data/reusables/actions/actions-do-not-trigger-workflows.md)）。

## 5. 未驗證
- 雲端接線（既有測試只用虛構資料與本機假伺服器，屬工程紀錄、不是驗收；[D-089](DECISION_LOG.md) 起停止執行、列「未驗」）：真實 GitHub API 的 ETag、409／422 與大檔上傳，Community Cloud 根層 secrets 轉環境變數、內容安全政策是否允許瀏覽器連 `api.github.com`、私人 APP 登入與登出、Safari 與實體手機的瀏覽器儲存。
- 部署：Snowflake 隱私聲明、喚醒耗時、手機實機表現、stlite 相容性。
- 引擎：雲端實機時間與記憶體（含整次請求 30 秒預算是否足夠）、真實高緊度條件下回溯最壞時間。
- 資料：第 4 節未確認項、真實下載成功路徑、`gaze.nta.gov.tw` 於 NAS 能否連線（`data_cli.py probe`）、停開／延期之官方明示紀錄、113 年 1 月 1 日規則說明之後有無獎級變更公告。
