# 擁有者電腦的真實資料核證工具（T-59，D-089）

**狀態：尚未在任何真實資料上執行過。** 只驗過「只含表頭的空資料 → 全部未驗」與不需資料的自我核對。L-A07 核過工具與操作範圍之前，不請 Owner 執行。本表不改清冊數量，清冊項目全部仍按未驗計。

## 指令
    py -3.12 -I -B scripts\real_data_check.py --data-dir <資料目錄> --report <報告.json>
        [--resume <上次報告.json>] [--expect-digest <受核程式雜湊>] [--python <有 numpy、pandas 的 Python>]

- D5、D6 只要有年度檔被產品拒收（`files_rejected` 大於 0）而其他項目沒有失敗，即記未驗（`files_rejected`），不記 PASS。
- 需要 numpy、pandas。目前的 Python 沒有時，依序找本庫 `.venv`、`C:\ls-nas\restore-venv`；都沒有就直接停止（結束碼 2）。工具不安裝任何套件。
- 時間：檢查階段上限 28 分鐘（另有前後兩次雜湊與一次複製；真實資料上未實測）。慢電腦上抽樣類檢查會少做並記為未驗（`time_limit`、`cases_left_out`）。
- 結束碼：0 無 FAIL／ERROR；1 有 FAIL／ERROR，或資料目錄前後不一致、暫存副本刪不掉；2 無法開始；3 沒有任何項目可驗。
- 接續：`--resume` 只沿用上次 PASS 的項目，其餘重跑；程式雜湊（`src`、`scripts`、`deploy` 的 .py 等）或資料雜湊任一不同即全部重跑並記 `refused_*`。

## 定版方式（請 Owner 執行前）
1. 給固定的 commit SHA，不給分支名稱；取得該 commit 的程式後執行。
2. 指令帶 `--expect-digest <L-A07 核過的程式雜湊>`，不符即不執行。之後任何併入改到 `src`、`scripts`、`deploy` 的 .py 等檔案都會改變雜湊，須重算並重新受核。
3. `--data-dir` 用含 `raw/` 與 `manifest.jsonl` 的完整資料目錄；只由密文包還原的目錄，D1、D5、D6、K1 會全部未驗。

## 操作範圍（供稽核）
- 資料目錄只讀（前後逐檔雜湊比對）。只把 `raw`、`observations`、`canonical`、`quarantine`、`daily` 與 `*.jsonl` 紀錄複製到系統暫存目錄的 `lotto-realcheck-*`，結束即刪；資料雜湊也只算這些；強制關閉視窗可能留下，需手動刪除。執行期間不要同時更新資料。
- 不下載、不上傳；檢查行程封鎖連線。不讀權杖或金鑰。不寫正式歷史庫。
- D6 在拋棄式副本上把**已存的年度檔**重匯一次（驗冪等），不重新下載、不寫回正式庫。
- 任何開獎資料列或欄位都不改（副本也不改）。改位元組只用於副本中的 `SHA256SUMS`、`META.json`、`manifest.jsonl`。
- 報告只有編號、判定、實際執行數、固定失敗代碼與彙總數、例外類別名稱、程式與資料雜湊、Python 版本與作業系統；沒有期別、日期、號碼、檔案內容、路徑、主機名。報告寫在 `--report`，不自動傳送。
- 12-25 之後引擎（#140）與基準（#150）改過：E1a、E1b、B1～B4 的舊結果不得沿用（報告欄位 `recheck_after_engine_change`）。

## 對照清冊
類別依 [Issue #1 的分級留言](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1)（8089640714）。輸入與斷言都和原檢查不同，**一律只算部分**；是否可列為替代由 L-A07 判定。清冊見 [資料層](CHECKS_data.md)、[引擎](CHECKS_engine.md)、[介面](CHECKS_ui.md)。

| 編號 | 類 | 組 | 部分涵蓋的清冊檢查（檔案 類別.檢查） | 沒涵蓋的部分 |
|---|---|---|---|---|
| D1 | A1 | D | data_pipeline StoreTest.raw_snapshot_and_manifest | 下載當下的寫入行為 |
| D2 | A1 | D | data_pipeline DrawTest.sorted_and_hash_round_trip | 缺值與亂序輸入 |
| D3 | A1 | D | data_pipeline QuarantineTest.conflict_is_isolated_and_stays_isolated（僅推導一致） | 衝突分支：真實資料沒有衝突就沒有執行 |
| D4 | A1 | D | data_pipeline DrawTest.gaps、BoundaryTest.inner_gap_splits_segments、QuarantineTest.two_periods_on_one_date | 只比對實際資料出現的情形；首期起點缺口 |
| D5 | A1 | D | data_official_format PaddedRowTest.trailing_empty_cells_do_not_shift_columns、PaddedRowTest.nine_digit_period_is_unchanged、MemberNameTest.big5_name_without_utf8_flag | 資料中沒出現的格式變體 |
| D6 | A1 | D | data_pipeline QuarantineTest.reimport_is_idempotent、UpdateTest.incremental_and_idempotent（匯入部分） | 下載、缺年重抓、失敗重試 |
| K1 | A1 | K | data_nas SnapshotTest.create_verify_and_versioning、damage_is_reported、restore_and_drill | 開獎檔被改、版本遞增、命令列、NAS 實機 |
| B1 | A2 | B | backtest_walk LeakageTest 三項 | 偵漏器抓得到偷看的反例（僅有「過去變短則結果不同」的靈敏度對照） |
| B2 | A2 | B、E1 | backtest_walk ReproducibilityTest.same_inputs_same_results、engine_properties ReproducibilityTest.same_input_same_output、engine_contract DataTest.history_hash_format | 跨機器、快取保留、時間受限 |
| E1a | A3 | E1 | engine_properties InvariantTest 四項、PredicateAgreementTest.random_parameters（僅預設與放寬後參數）、engine_contract DataTest.each_history_condition_shortage | 隨機參數、覆核器抓違規、時限與節點分支 |
| E1b | A3 | E1 | engine_counts CountTest.history_condition | 非預設參數；不依歷史的條件（A05） |
| G1 | A4 | G | engine_prizes GradingTest.eight_and_ten_tier_tables_give_the_spec_combination_counts、PeriodBoundaryTest.each_period_picks_its_own_table、rules_from_113_row_by_row | 未核實期別、邊界期、官方文件比對 |
| G2 | A4 | G | ui_prize PrizeTest 的兩項對獎、TierTest.verified_periods_name_the_tier、engine_prizes GradingTest.batch_over_periods_and_tickets | 批次頁、手動輸入拒絕、頁面顯示 |
| B3 | A4 | B | backtest_walk GradingTest.hits_extra_and_tiers、each_period_uses_its_own_table_and_every_tier_is_counted_as_a_test | 未核實期別、缺特別號（資料沒有就沒執行）、非法輸入 |
| B4 | B | B | backtest_walk ChanceTest.random_strategy_falls_inside_the_simulated_range（目的相同、方法不同） | 二項檢定分支、H4／H6 關閉 |
| S1 | B | S | stats_main MainStatisticsTest.hand_made_input、parsed_history_is_accepted、UniformityTest.statistic_and_correction | 畫面、不合法輸入 |
| S2 | B | S | stats_extra ExtraStatisticsTest.window_counts_gaps_and_rates、short_window_and_full_history、hot_cold_need_enough_history | 缺值處理（資料沒有就沒執行）、不合法輸入 |

## 本工具不驗（報告內一律列未驗）
- D7 儲存列被改即拒絕、D8 壞列整檔拒絕、D9 衝突隔離與不覆寫歷史（A1）：要改開獎列才能觸發，改出來就是虛構開獎資料。需靜態核證或不變量證明。
- B5 缺特別號不補值（A4）：清空欄位同樣是虛構資料。需靜態核證。
- A5 權限、加密、簽章、撤權、防回放：需實際權杖、私人庫、雲端。A6 NAS 其他專案、A7 來源使用條件：需實機與實際回應。
- 頁面行為、NAS 安裝與升級、不依歷史的全空間窮舉（A05）、上限與併發及失敗分支。
- 清冊中上表未列名的檢查。

## 第一次在 Owner 電腦執行的風險
- 各檢查的主體從未讀過真實資料；可能出現 ERROR 或因工具本身有誤的 FAIL。先看失敗代碼，修正後換新版本需整批重跑（程式雜湊改變）。
- 既有一鍵收集指令固定在舊版本，不含本工具；需另行取得受核版本的程式。
- 耗時與記憶體未在該電腦實測（全組合比對約需數百 MB）。
