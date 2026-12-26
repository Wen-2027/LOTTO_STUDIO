# 待真實資料核證的原檢查（D-089）

這裡保存因使用虛構、模擬或開獎形狀輸入而停止執行的測試原檔。檔案內容與凍結前的 next 逐位元相同，檔名加上 `frozen_`，任何執行器都不會發現或匯入它們。**不得執行、不得由 tests/unit 匯入。**

停止執行就是防護變弱。雜湊凍結不是防護，只保證受影響的產品檔被改動時一定被看見。下列每一項「未驗」都是發布阻擋項。

## 清單
- [資料層](CHECKS_data.md)
- [引擎、回測、統計](CHECKS_engine.md)
- [NAS](CHECKS_nas.md)
- [介面](CHECKS_ui.md)
- [產品檔凍結清單](FREEZE.md)

## 數量
38 個凍結原檔內的原檢查共 654 項（未含內容沒有改動、仍照常執行的測試檔）：235 項原樣仍執行（已有替代（可執行））；222 項只剩同名縮減版（未驗（部分））；197 項完全未執行（未驗）。未驗合計 419 項。

| 原檔 | 原樣執行 | 縮減版 | 未執行 |
|---|---|---|---|
| frozen_test_backtest_walk.py | 2 | 1 | 16 |
| frozen_test_data_acceptance.py | 3 | 2 | 14 |
| frozen_test_data_bundle.py | 31 | 4 | 7 |
| frozen_test_data_corroboration.py | 0 | 1 | 8 |
| frozen_test_data_daily.py | 1 | 14 | 24 |
| frozen_test_data_due.py | 0 | 39 | 12 |
| frozen_test_data_github_store.py | 16 | 6 | 2 |
| frozen_test_data_nas.py | 11 | 6 | 0 |
| frozen_test_data_official_format.py | 3 | 1 | 5 |
| frozen_test_data_pipeline.py | 42 | 6 | 25 |
| frozen_test_engine_concurrency.py | 0 | 2 | 0 |
| frozen_test_engine_contract.py | 5 | 2 | 4 |
| frozen_test_engine_counts.py | 8 | 1 | 1 |
| frozen_test_engine_golden.py | 0 | 1 | 0 |
| frozen_test_engine_prizes.py | 8 | 1 | 0 |
| frozen_test_engine_properties.py | 6 | 7 | 5 |
| frozen_test_engine_shared_bitmaps.py | 3 | 4 | 0 |
| frozen_test_engine_solving.py | 40 | 13 | 0 |
| frozen_test_engine_support.py | 0 | 0 | 0 |
| frozen_test_nas_install.py | 11 | 41 | 0 |
| frozen_test_nas_one_key.py | 0 | 15 | 1 |
| frozen_test_nas_owner_pc.py | 0 | 11 | 0 |
| frozen_test_stats_extra.py | 1 | 2 | 4 |
| frozen_test_stats_main.py | 1 | 1 | 4 |
| frozen_test_ui_analysis.py | 4 | 0 | 2 |
| frozen_test_ui_app.py | 20 | 0 | 6 |
| frozen_test_ui_attribution.py | 0 | 3 | 5 |
| frozen_test_ui_backtest.py | 0 | 2 | 5 |
| frozen_test_ui_batch_prize.py | 0 | 2 | 7 |
| frozen_test_ui_corroborated.py | 0 | 0 | 3 |
| frozen_test_ui_health.py | 0 | 2 | 5 |
| frozen_test_ui_local_data.py | 0 | 8 | 7 |
| frozen_test_ui_prize.py | 5 | 1 | 4 |
| frozen_test_ui_records.py | 5 | 3 | 0 |
| frozen_test_ui_remote_data.py | 8 | 14 | 3 |
| frozen_test_ui_stats.py | 1 | 0 | 1 |
| frozen_test_ui_stats_page.py | 0 | 1 | 3 |
| frozen_test_ui_update_overview.py | 0 | 5 | 14 |

## 本分支新增、現在可執行的部分替代
下列新增檢查都不足以把任何原檢查改列為已有替代。

- `tests/unit/test_backtest_no_lookahead.py`：靜態檢查 walk.py 只把 `segment[:t]` 交給策略、EngineStrategy 只由此建歷史。看不到其他管道的洩漏。
- `tests/unit/test_backtest_baseline.py`：精確隨機票券基準的不變量（總和、閉式超幾何與二項、相依、跨期可加、尾端慣例），只用規則與期數。不經走步結果，看不到接線、分期獎級表或缺特別號的錯誤。
- `tests/unit/test_data_daily.py`：不用開獎列的直接檢查（用字停讀、非結果頁拒絕、停讀與人工解除、壞檔具名、快照收錄每日資料夾）。
- `tests/unit/test_check_repo.py`：凍結清單與匯入禁令本身的檢查。

## 判定標準
- 開獎形狀：虛構的資料列、期號加日期或號碼、開獎日清單（含例外加開停開日）、號碼次數或列數日期摘要。一律移入本目錄。
- 保留於 tests/unit 並請稽核覆核者：使用者或引擎產生的候選票；只用來選規則表、不附任何紀錄的期號（test_engine_prizes、test_ui_prize，含裸命中數陣列）；操作時間戳與時鐘值（日誌、建包、取得時間、現在時刻）；讀產品內建公告常數的行事曆與錨點檢查；中繼資料中的年度標籤（年度檔名 998、999）。
- 非開獎形狀的虛構輸入仍保留：不透明位元組、假金鑰與秘密、假伺服器回應、虛構的下載與操作紀錄、隨機產生的條件參數。若裁定的「假資料」涵蓋這些，需另一輪處理。

## 尚待裁定或稽核
- 本目錄的原檔仍含虛構的開獎形狀資料，只是不執行。是否允許留存於儲存庫，需 A07 與 Owner 判定。
- 有些行為（衝突隔離、壞列整檔拒絕、偵漏器抓得到偷看）必須改動資料列才能觸發；只用真實資料無法執行到，不能以真實資料取代。

## 更新與回復
- 產品檔要改：同一 PR 更新 FREEZE.md 該列雜湊，理由欄寫明改了什麼、為何、哪些未驗項受影響，經獨立稽核才可合併。`python3 tools/check_repo.py` 會擋下雜湊不符或檔案遺失。
- 原檢查取得合規的可執行替代並經稽核後，才可把清單中的該項改列，並指明替代檢查。
- 回復原檔時須連同它匯入的輔助模組以原檔名一起放回；只有輸入合規時才可放回。
