# 待真實資料核證的原檢查（D-089）

這裡保存因使用虛構、模擬或人工編造的輸入而停止執行的測試原檔。`frozen_*.py` 是停止執行前的 tests/unit 原檔（逐位元相同）；`frozen_g8_*.py` 是第二輪停止前的版本，只登錄第一份原檔沒有的檢查。任何執行器都不會發現或匯入它們。**不得執行、不得由 tests/unit 匯入。**

停止執行就是防護變弱。雜湊凍結不是防護，只保證受影響的產品檔被改動時一定被看見。下列每一項「未驗」都是發布阻擋項。

## 清單
- [分組與所需真實資料](GROUPS.md)
- [資料層](CHECKS_data.md)
- [引擎、回測、統計](CHECKS_engine.md)
- [NAS](CHECKS_nas.md)
- [介面](CHECKS_ui.md)
- [治理工具](CHECKS_tools.md)
- [產品檔凍結清單](FREEZE.md)
- [密文包與私人庫（C、R 組）補核證](CRYPTO_C_R.md)
- [擁有者電腦的真實資料核證工具（部分涵蓋，尚未在真實資料執行）](REAL_DATA_CHECK.md)
- [S07／S09 指標：推導、靜態核證與重算工具（T-95，尚未在真實資料執行）](S07_S09.md)

## 數量（第二輪重算）
| 範圍 | 合計 | 原樣執行 | 另寫替代 | 縮減版 | 未執行 |
|---|---|---|---|---|---|
| 第一輪原檔的原檢查 | 654 | 92 | 14 | 147 | 401 |
| 第一輪新增、本輪受影響的檢查 | 28 | 3 | 0 | 9 | 16 |
| 本輪新保存原檔的檢查 | 83 | 24 | 0 | 3 | 56 |
| T-91 補登的原檢查（frozen_test_bought.py） | 4 | 0 | 0 | 2 | 2 |
| 清冊合計 | 769 | 119 | 14 | 161 | 475 |

未驗（縮減版加未執行）合計 636 項。T-92 起，engine_properties、engine_solving 兩列的「原樣執行」欄含指名替代（清冊以 `→` 標示，L-A07 於 PR 293 判定可接受）。「另寫替代」為 T-87 以新檢查取代的 6 項（PR 292）與 T-88 的 8 項（PR 294 第二稽核接受），清冊列「已有替代」。第一輪的「235 項原樣執行」作廢，改為 86 項（D-094 守門清單與 T-83 後的任務紀錄測試調整後為 84 項；D-102 三層介面改版後為 78 項：6 項介面檢查因控制項搬層改了路徑，改列未驗；同檔其餘檢查經共用的 `start()` 改在進階層執行，斷言未改，L-A07 於 PR 181 判定等效，含 `test_ui_pass_ratio.start()` 2 項與 `test_ui_beta.OFFLINE_SCRIPT` 1 項；這些檢查不再涵蓋預設的簡單層）。T-124 畫面狀態代碼改中文：另有 5 項介面檢查只改代碼斷言文字，改列未驗（部分），是否等效待 L-A07 核證。內容沒有改動、也沒有受影響的測試檔不列入上表。

下表各列、上表合計與「未驗」合計由 `tools/check_repo.py` 逐檔與 `CHECKS_*.md` 核對（T-119）：「原樣執行」欄含同一檢查原樣仍在者及 T-92 的指名替代；T-87、T-88 的指名替代記在檔名後的「另寫替代」；「部分替代」計入「未執行」。「同一檢查原樣」的項目，不論有無 `→`，工具都比對函式本體（T-133；docstring 不算，檔內共用函式與常數不比）。

下表各列、上表合計與「未驗」合計由 `tools/check_repo.py` 逐檔與 `CHECKS_*.md` 核對（T-119）：「原樣執行」欄含同一檢查原樣仍在者及 T-92 的指名替代；T-87、T-88 的指名替代記在檔名後的「另寫替代」；「部分替代」計入「未執行」。

| 原檔 | 原樣執行 | 縮減版 | 未執行 |
|---|---|---|---|
| frozen_g8_test_backtest_walk.py | 1 | 4 | 0 |
| frozen_g8_test_data_acceptance.py | 0 | 0 | 1 |
| frozen_g8_test_data_bundle.py | 0 | 0 | 1 |
| frozen_g8_test_data_daily.py | 0 | 0 | 7 |
| frozen_g8_test_data_due.py | 0 | 0 | 1 |
| frozen_g8_test_data_official_format.py | 0 | 1 | 0 |
| frozen_g8_test_data_pipeline.py | 2 | 2 | 2 |
| frozen_g8_test_ui_analysis.py | 0 | 0 | 1 |
| frozen_g8_test_ui_batch_prize.py | 0 | 1 | 0 |
| frozen_g8_test_ui_local_data.py | 0 | 1 | 0 |
| frozen_g8_test_ui_remote_data.py | 0 | 0 | 2 |
| frozen_g8_test_ui_update_overview.py | 0 | 0 | 1 |
| frozen_test_backtest_walk.py | 2 | 0 | 17 |
| frozen_test_bought.py | 0 | 2 | 2 |
| frozen_test_check_repo.py | 7 | 1 | 27 |
| frozen_test_data_acceptance.py | 2 | 1 | 16 |
| frozen_test_data_bundle.py | 0 | 15 | 27 |
| frozen_test_data_corroboration.py | 0 | 0 | 9 |
| frozen_test_data_daily.py | 1 | 1 | 37 |
| frozen_test_data_due.py（另有 6 項另寫替代） | 0 | 1 | 44 |
| frozen_test_data_github_store.py | 0 | 3 | 21 |
| frozen_test_data_nas.py | 5 | 2 | 10 |
| frozen_test_data_official_format.py | 0 | 0 | 9 |
| frozen_test_data_pipeline.py | 2 | 5 | 66 |
| frozen_test_engine_concurrency.py | 0 | 2 | 0 |
| frozen_test_engine_contract.py | 5 | 2 | 4 |
| frozen_test_engine_counts.py | 7 | 2 | 1 |
| frozen_test_engine_golden.py | 0 | 1 | 0 |
| frozen_test_engine_memory.py | 1 | 1 | 1 |
| frozen_test_engine_prizes.py | 1 | 6 | 2 |
| frozen_test_engine_properties.py | 8 | 4 | 6 |
| frozen_test_engine_shared_bitmaps.py | 0 | 4 | 3 |
| frozen_test_engine_solving.py | 39 | 5 | 9 |
| frozen_test_nas_check_store.py | 1 | 4 | 2 |
| frozen_test_nas_install.py（另有 6 項另寫替代） | 1 | 35 | 10 |
| frozen_test_nas_one_key.py | 1 | 9 | 6 |
| frozen_test_nas_owner_pc.py（另有 2 項另寫替代） | 1 | 8 | 0 |
| frozen_test_stats_extra.py | 1 | 1 | 5 |
| frozen_test_stats_main.py | 1 | 1 | 4 |
| frozen_test_status.py | 2 | 1 | 13 |
| frozen_test_ui_analysis.py | 2 | 1 | 3 |
| frozen_test_ui_app.py | 10 | 8 | 8 |
| frozen_test_ui_attribution.py | 0 | 1 | 7 |
| frozen_test_ui_backtest.py | 0 | 2 | 5 |
| frozen_test_ui_batch_prize.py | 0 | 2 | 7 |
| frozen_test_ui_beta.py | 4 | 4 | 1 |
| frozen_test_ui_corroborated.py | 0 | 0 | 3 |
| frozen_test_ui_health.py | 0 | 2 | 5 |
| frozen_test_ui_local_data.py | 0 | 6 | 9 |
| frozen_test_ui_pass_ratio.py | 2 | 1 | 1 |
| frozen_test_ui_prize.py | 0 | 1 | 9 |
| frozen_test_ui_profile.py | 0 | 1 | 2 |
| frozen_test_ui_records.py | 0 | 3 | 5 |
| frozen_test_ui_remote_data.py | 8 | 1 | 16 |
| frozen_test_ui_stats.py | 1 | 0 | 1 |
| frozen_test_ui_stats_page.py | 0 | 1 | 3 |
| frozen_test_ui_update_overview.py | 0 | 1 | 18 |
| frozen_test_ui_upload_guard.py | 1 | 0 | 5 |

## 本輪新增、可執行的部分替代
除註明者或清冊以 `→` 指名者外，均不足以把任何原檢查改列為已有替代，也不主張等效。

- 不需歷史的硬性規則、必選／排除／尾數／第二區指定、鎖定與放寬順序、節點上限、少量候選的窮舉裝箱（`test_engine_user_rules.py`，T-92）。S01、S06、S07、S13、S14 未涵蓋；介面把尾數併入排除號的接線由既有 `test_ui_app` 涵蓋。
- 密文包：依 deploy/nas/README.md 的方式每次新產金鑰，只含表頭的資料檔、本庫 HEAD、系統時間；逐位元組竄改、截斷、錯誤金鑰、版本降級、無簽章。
- 整個組合空間每 997 取一的精確切片：向量化條件對獨立覆核器、畫面量值對引擎。
- 引擎覆核器：拿實際產生的票改寫或重複後須被抓到。
- 時段守衛：當日 1440 分鐘全部列舉。
- 只含表頭的快照：驗證、還原、改動後抓出。
- 空資料的到期報告（現在時刻）；本庫真實路徑的資料目錄拒絕。
- 紀錄、設定檔：只用產品自己產生的內容往返與改壞。
- 忙碌中的通過比例：真實鎖。
- 清冊與 settings.json：改壞真實副本須被擋；CHECKPOINT 只換產生區。
- 密文包、寫入防護、拒絕設定、撤權與防回放的結構（`test_crypto_access.py`，範圍與缺口見 [CRYPTO_C_R](CRYPTO_C_R.md)）。
- 精確隨機票券基準（`test_backtest_baseline.py`，T-59）：總和、閉式超幾何與二項、相依、跨期可加、尾端慣例，只用規則、合法參數與期數。不經走步結果，看不到接線、分期獎級表、缺特別號的錯誤；超限注數的拒絕未驗。
- 每日來源與到期判定（`test_data_daily_static.py`、`test_data_due_static.py`，T-87）：原始碼順序靜態核證、產品常數、公告的加開期號與佐證錨點、由規則表推出的日期、真實時間、空資料狀態。到期判定 6 項列為已有替代（L-A07 已接受；件數見上表「另寫替代」），其餘只列部分替代，逐項見 [CHECKS_data](CHECKS_data.md)。
- NAS（T-88，`test_nas_*.py`）：真實暫存資料夾、只含表頭的資料檔與改動位元組、本機 sh／tar／ssh（只連本機關閉埠）、靜態核證。逐項範圍見 [NAS](CHECKS_nas.md)；其中列「已有替代」者待 L-A07 核證。保留時段內執行時，一鍵工具的實跑分支只驗到「不開始」。

## 判定標準（L-A00 裁定，維持 Owner D-089）
- 停止執行：虛構開獎資料、假伺服器回應、假權杖、假金鑰、虛構操作紀錄、模擬 DSM 輸出、人工編造的時間紀錄、手造檔案內容、替身 session_state、虛構庫名、手打期號與日期；改名亦同。有疑義一律列未驗。
- 可執行：實際取得的來源回應、正式產生器的真實金鑰、系統時間、精確數學、靜態核證、合法參數、真實產物的竄改、只含表頭的空資料狀態。
- 可執行（[PR #148](https://github.com/Wen-2027/LOTTO_STUDIO/pull/148) 稽核 P3）：真實程式拒絕真實的不合法參數不屬假資料。限該檢查完全不含上列停止執行的輸入（如虛構庫名、假權杖、手打日期）；含有者仍停止。原檢查逐項核對後才改列，件數尚未變動。
- 界線（[PR #152](https://github.com/Wen-2027/LOTTO_STUDIO/pull/152) 稽核 P3-1）：只供長度閘門、解析前即拒絕、不模仿任何格式的全零或亂數位元組，不屬手造檔案內容。

## 拿不準、按未驗處理（裁定後可回復）
- 改產品常數的上限後觸發分支（快取、讓渡、細化時間）。
- 為觸發分支而注入例外或代用回傳值。
- 手打的期號、日期與時刻（即使取自公告或規則表）；行事曆涵蓋範圍測試。
- 抽象候選遮罩與隨機參數。

## 拿不準、保留執行（請 A07 覆核）
- 時段守衛以當日日期加列舉分鐘建構時刻值。
- 合法參數改短時間上限（忙碌提示）；離線探針以例外擋下連線（預期永不觸發）。
- 以 `wraps=` 或預期永不呼叫的探針觀察實際函式。
- 把真實回應、真實紀錄或真實產物改一欄作竄改測試（含改寫 CHECKPOINT、清冊、settings.json 的副本）。
- 正式產生器以固定種子產生的候選票（合法參數；對應檢查列「部分」，[L-A07 #150](https://github.com/Wen-2027/LOTTO_STUDIO/pull/150#issuecomment-8089398540)）。
- 只含表頭的資料檔（SPEC 空資料狀態）。
- 排除規則累計器（`test_exclusion_state.py`，T-93）：以產品規則的排除個數列舉全部可能的命中數序列、逐切點比對；不含號碼與期別。有歷史的接續與拒收只由 `research_check.py` 核對（未驗）。
- 全歷史回測工具（`test_backtest_full.py`，T-102）：空資料目錄、參數檢查、進度檔的損壞與不符拒收、分批寫檔與真實中斷訊號後接續（每「期」只加一個沒有號碼的期數）；只給期數與注數核對基準期望值。走步、彙總與檢定輸出未驗。
- 預期值中的字面常數（組合數、官方級距列、時段界線、允許清單）。

## 尚待裁定或稽核
- 本目錄的原檔仍含虛構內容，只是不執行。是否允許留存於儲存庫，需 A07 與 Owner 判定。
- 有些行為（衝突隔離、壞列整檔拒絕、偵漏器抓得到偷看、拒絕回應後停讀）只用真實資料無法執行到。

## 更新與回復
- 產品檔要改：同一 PR 更新 FREEZE.md 該列雜湊，理由欄寫明改了什麼、為何、哪些未驗項受影響，經獨立稽核才可合併。`python3 tools/check_repo.py` 會擋下雜湊不符或檔案遺失。
- 原檢查取得合規的可執行替代並經稽核後，才可把清單中的該項改列，並指明替代檢查。
- 回復原檔時須連同它匯入的輔助模組以原檔名一起放回；只有輸入合規時才可放回。
