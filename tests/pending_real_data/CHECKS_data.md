# 待驗檢查清單（data）

說明與規則見 [README](README.md)，分組與所需真實資料見 [GROUPS](GROUPS.md)。本檔列出的「未驗」全部未通過，不得寫成已驗證。

## frozen_test_data_acceptance.py
防護：一次性驗收工具：只輸出彙總、不外洩開獎內容、偵漏檢查能抓到偷看、失敗步驟算失敗
產品檔：scripts/acceptance_checks.py, scripts/owner_acceptance.py, scripts/data_cli.py, src/lotto_studio/backtest/walk.py, src/lotto_studio/stats/main.py
替代方式（擬，未執行）：擁有者端以真實資料跑 recheck 並人工核對彙總；偵漏器抓得到偷看的反例，只能以靜態檢查或維持未驗
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- AcceptanceTest.test_recheck_refuses_without_imported_data_or_inside_the_repository
- AcceptanceTest.test_ticket_ceilings_follow_spec_2
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- AcceptanceTest.test_refuses_without_input_or_inside_the_repository
### 未驗：未執行；發布阻擋
- AcceptanceTest.test_end_to_end_is_repeatable_and_aggregate_only
- AcceptanceTest.test_recheck_measures_the_stored_data_without_zips_or_writes
- AcceptanceTest.test_recheck_keeps_the_floor_and_takes_chosen_games
- AcceptanceTest.test_corroborated_boundaries_are_reported
- AcceptanceTest.test_gaps_are_listed_by_period_identifier
- AcceptanceTest.test_the_newest_run_is_measured_when_it_is_not_the_longest
- AcceptanceTest.test_a_mismatch_on_the_newest_run_only_says_which_run
- AcceptanceTest.test_a_disagreeing_check_or_a_failing_step_is_a_failure
- AcceptanceTest.test_cross_check_notices_a_wrong_statistic
- AcceptanceTest.test_leakage_check_notices_tickets_that_change
- AcceptanceTest.test_leakage_check_notices_a_walk_that_shows_the_judged_draw
- AcceptanceTest.test_a_damaged_period_cell_never_reaches_the_report
- AcceptanceTest.test_only_period_identifiers_are_listed_from_stored_data
- AcceptanceTest.test_short_backtest_is_not_reported
- AcceptanceTest.test_bad_files_are_explained_without_their_content
- AcceptanceTest.test_unexpected_errors_withhold_details

## frozen_g8_test_data_acceptance.py
防護：第一輪新增的檢查（原版保存）：一次性驗收工具：只輸出彙總、不外洩開獎內容、偵漏檢查能抓到偷看、失敗步驟算失敗
產品檔：scripts/acceptance_checks.py, scripts/owner_acceptance.py, scripts/data_cli.py, src/lotto_studio/backtest/walk.py, src/lotto_studio/stats/main.py
替代方式（擬，未執行）：擁有者端以真實資料跑 recheck 並人工核對彙總；偵漏器抓得到偷看的反例，只能以靜態檢查或維持未驗
### 未驗：未執行；發布阻擋
- AcceptanceTest.test_broken_and_unmatched_archives_are_explained_without_their_content

## frozen_test_data_bundle.py
防護：雲端傳輸逐列許可（一列不許即全部停止）、停用來源不送、加密包驗證
產品檔：src/lotto_studio/data/publish.py, src/lotto_studio/data/bundle.py, src/lotto_studio/data/quality.py, src/lotto_studio/data/daily.py, src/lotto_studio/data/blobstore.py, src/lotto_studio/data/provenance.py, scripts/data_cli.py
替代方式（擬，未執行）：NAS 以真實資料發布並核對送出與被拒的來源；靜態檢查 publish() 只經逐列檢查取得位元組
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- BundleTest.test_round_trip
- BundleTest.test_any_changed_byte_is_refused
- BundleTest.test_wrong_key_and_bad_keys
- BundleTest.test_every_truncation_and_extension_is_refused
- BundleTest.test_reader_refuses_a_bundle_older_than_its_floor
- TemplateTest.test_every_implementation_refuses_raw_bytes
- TemplateTest.test_get_and_put_cannot_be_replaced
- SignatureTest.test_the_server_opens_what_the_nas_signed
- SignatureTest.test_the_signing_seed_is_derived_for_signing_alone
- SignatureTest.test_any_changed_byte_truncation_or_extension
- SignatureTest.test_another_key_no_signature_and_version_3
- SignatureTest.test_the_verify_key_is_not_taken_for_the_bundle_key
- VersionThreeTest.test_a_version_4_bundle_cannot_pass_as_unsigned
- PublishTest.test_allow_list_is_what_the_owner_permitted
- PublishTest.test_empty_missing_or_damaged_files_send_nothing
### 未驗：未執行；發布阻擋
- BundleTest.test_size_limits
- BundleTest.test_created_at_must_be_a_real_time
- BundleTest.test_reader_refuses_a_bundle_dated_ahead_of_now
- BundleTest.test_source_records_round_trip
- BundleTest.test_bad_source_records_are_refused_both_ways
- BundleTest.test_only_the_two_known_members
- BundleTest.test_daily_files_may_be_there_or_not
- BundleTest.test_strict_manifest
- StoreTest.test_get_put_and_replace
- StoreTest.test_failed_write_keeps_the_old_bundle
- StoreTest.test_size_limit_both_ways
- SignatureTest.test_manifest_and_members_are_bound_together
- SignatureTest.test_size_and_time_limits_hold_for_a_signed_bundle
- VersionThreeTest.test_restored_byte_for_byte
- VersionThreeTest.test_it_knows_no_daily_files
- VersionThreeTest.test_the_app_refuses_it
- PublishTest.test_pack_then_put_cannot_skip_the_check
- PublishTest.test_every_other_source_is_refused
- PublishTest.test_one_refused_row_in_either_file_stops_everything
- PublishTest.test_allowed_made_up_source_round_trips
- PublishTest.test_each_file_has_its_own_sources
- PublishTest.test_a_bad_daily_file_is_left_out_with_its_reason
- PublishTest.test_a_new_daily_row_is_sent_and_nothing_else_of_that_source
- PublishTest.test_a_source_switched_off_or_not_allowed_is_not_sent
- PublishTest.test_the_mark_of_the_version_before_sends_again
- PublishTest.test_source_facts_of_the_manifest_go_along
- PublishTest.test_command_line_refuses_with_exit_2

## frozen_g8_test_data_bundle.py
防護：第一輪新增的檢查（原版保存）：雲端傳輸逐列許可（一列不許即全部停止）、停用來源不送、加密包驗證
產品檔：src/lotto_studio/data/publish.py, src/lotto_studio/data/bundle.py, src/lotto_studio/data/quality.py, src/lotto_studio/data/daily.py, src/lotto_studio/data/blobstore.py, src/lotto_studio/data/provenance.py, scripts/data_cli.py
替代方式（擬，未執行）：NAS 以真實資料發布並核對送出與被拒的來源；靜態檢查 publish() 只經逐列檢查取得位元組
### 未驗：未執行；發布阻擋
- PublishTest.test_an_allowed_source_round_trips

## frozen_test_data_corroboration.py
防護：跨年併段的資料一致性規則、錨點矛盾時不併、官方行事曆優先
產品檔：src/lotto_studio/data/quality.py, src/lotto_studio/data/schedule.py, src/lotto_studio/data/draws.py
替代方式（擬，未執行）：擁有者端以真實跨年段重算並對照公告；矛盾分支用靜態檢查
### 未驗：未執行；發布阻擋
- CorroborationTest.test_anchors_are_on_the_rule_weekdays
- CorroborationTest.test_joins_and_stays_marked
- CorroborationTest.test_a_full_anchor_year_agrees
- CorroborationTest.test_earlier_year_must_be_complete_and_exact
- CorroborationTest.test_later_year_must_be_a_consistent_prefix
- CorroborationTest.test_anchor_contradiction_or_absence
- CorroborationTest.test_ineligible_quarantined_or_duplicated_rows
- CorroborationTest.test_official_calendar_is_never_overridden
- CorroborationTest.test_lotto_is_unaffected

## frozen_test_data_daily.py
防護：每日來源解析、異常整頁拒絕、讀取次數與間隔、續接判定、與年度資料比對、停讀
產品檔：src/lotto_studio/data/daily.py, src/lotto_studio/data/routine.py, src/lotto_studio/data/due.py, src/lotto_studio/data/quality.py, src/lotto_studio/data/snapshot.py, src/lotto_studio/data/fetch.py, src/lotto_studio/data/robots.py, src/lotto_studio/data/publish.py, src/lotto_studio/data/bundle.py, src/lotto_studio/ui/local_data.py, src/lotto_studio/ui/health_view.py, scripts/data_cli.py
替代方式（擬，未執行）：NAS 存下的真實回應（不進儲存庫）離線重放解析與比對；讀取次數以 NAS 日誌觀察；存取拒絕與停讀在 tests/unit 有部分直接檢查
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- ReleaseTest.test_sent_encrypted_in_its_own_file_but_not_published
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- CommandTest.test_the_times_are_shared_and_avoid_the_reserved_hour
### 未驗：未執行；發布阻擋
- ReconcileTest.test_the_snapshot_holds_the_daily_rows
- DisplayTest.test_a_stop_is_shown
### 未驗（部分替代，T-87）：原檢查未通過；所列新檢查只涵蓋一部分；發布阻擋
- PageTest.test_only_period_date_and_numbers_are_taken → `test_data_daily_static.py::ConditionTest.test_the_row_patterns_take_period_date_and_numbers_only`（另 靜態：`test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`、`test_data_daily_static.py::SourceTest.test_the_yearly_data_are_never_written`；未涵蓋：沒有解析任何頁面、沒有比對存下的列）
- PageTest.test_anything_unexpected_rejects_the_whole_page_and_stops → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（另 `test_data_daily_static.py::SourceTest.test_nothing_rejected_is_swallowed`；期別推算 `test_data_daily_static.py::PeriodTest.test_announced_lotto_sequences_within_a_year_and_across_years`；未涵蓋：沒有任何壞頁實際被拒或停讀；號碼值域與重複由 draws 把關，本項未驗）
- PageTest.test_wording_about_rights_or_robots_stops_and_is_not_kept → `test_data_daily_static.py::ConditionTest.test_every_wording_that_stops_is_still_listed`（另 靜態：`test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（先查字樣才保存與解析）；未涵蓋：沒有任何含字樣的頁面）
- PageTest.test_a_new_year_starts_at_one → `test_data_daily_static.py::PeriodTest.test_announced_lotto_sequences_within_a_year_and_across_years`（只執行 `_checked` 的期別推算敘述；未涵蓋：未執行整個 `_checked` 與入庫）
- AccessTest.test_one_read_per_draw_and_only_after_it_is_due → `test_data_daily_static.py::EmptyStateTest.test_the_first_read_is_at_the_due_time_of_the_earlier_draw`（另 靜態：`test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`、`test_data_daily_static.py::SourceTest.test_one_request_and_only_after_the_gate`；未涵蓋：讀過之後不再讀）
- AccessTest.test_four_reads_at_the_set_times → `test_data_daily_static.py::ConditionTest.test_the_conditions_of_use`（另 靜態：`test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（`next_read` 計次）；未涵蓋：累計次數與實際讀取時刻）
- AccessTest.test_reads_are_never_closer_than_an_hour → `test_data_daily_static.py::ConditionTest.test_the_conditions_of_use`（另 靜態：`test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（`MIN_WAIT`）；未涵蓋：有讀取紀錄時的間隔實跑）
- AccessTest.test_the_page_time_is_logged → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（靜態：有寫入 `page_modified`；未涵蓋：標頭時間的解析與紀錄內容）
- AccessTest.test_a_longer_wait_is_kept → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（靜態：`until` 寫入並取最大值；未涵蓋：伺服器要求等候的實跑）
- AccessTest.test_a_wait_reaches_beyond_the_next_draw → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（靜態：`until` 不分期別取最大值；未涵蓋：伺服器要求等候的實跑）
- AccessTest.test_a_read_counts_even_if_nothing_can_be_stored → `test_data_daily_static.py::SourceTest.test_one_request_and_only_after_the_gate`（另 靜態：`test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（先記 `started` 才請求）；未涵蓋：儲存失敗的實跑）
- AccessTest.test_no_read_that_cannot_be_counted → `test_data_daily_static.py::EmptyStateTest.test_an_unreadable_log_allows_no_read`（另 靜態：`test_data_daily_static.py::SourceTest.test_one_request_and_only_after_the_gate`；未涵蓋：紀錄寫入失敗時不請求的實跑）
- AccessTest.test_a_line_cut_off_does_not_swallow_the_next → `test_data_daily_static.py::EmptyStateTest.test_a_cut_off_line_does_not_swallow_the_next`（截短產品自己寫的紀錄列；未涵蓋：經實際讀取累計的次數）
- AccessTest.test_a_refusal_holds_without_the_stop_file → `test_data_daily_static.py::EmptyStateTest.test_a_stop_holds_by_the_file_or_the_log_until_resumed`（只有紀錄、沒有停止檔；未涵蓋：由拒絕回應觸發、停止檔寫入失敗）
- AccessTest.test_refusals_stop_until_a_person_resumes → `test_data_daily_static.py::EmptyStateTest.test_a_stop_holds_by_the_file_or_the_log_until_resumed`（另 靜態：`test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（拒絕判定式）；未涵蓋：任何拒絕回應）
- AccessTest.test_robots_rules_that_allow_the_page → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（靜態：`_fetch` 先查 robots 才取頁；未涵蓋：robots 內容的判讀）
- AccessTest.test_only_that_page_no_other_host_and_a_neutral_name → `test_data_daily_static.py::ConditionTest.test_only_that_page_and_a_neutral_name`（另 靜態：`test_data_daily_static.py::SourceTest.test_a_redirect_is_never_followed_for_the_page`；未涵蓋：轉址守衛實跑）
- AccessTest.test_switched_off_requests_nothing → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（靜態：`next_read` 先查是否啟用；未涵蓋：關閉來源時的實跑）
- AccessTest.test_switched_off_uses_no_stored_row_either → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（靜態：`read`、`halted` 先查是否啟用；未涵蓋：關閉來源時的實跑與畫面）
- ReconcileTest.test_equal_rows_are_confirmed → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（另 靜態：`test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`（`awaiting_dates`）；未涵蓋：任何列比對）
- ReconcileTest.test_only_the_daily_row_is_set_aside → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（另 `test_data_daily_static.py::SourceTest.test_the_yearly_data_are_never_written`；未涵蓋：任何列比對與隔離實跑）
- ReconcileTest.test_a_set_aside_row_is_no_basis_for_the_next_period → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（靜態：`_known` 排除 `mismatched`；未涵蓋：任何列比對）
- DisplayTest.test_an_old_gap_stays_visible_whatever_daily_rows_follow → `test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`（靜態：檢查起日取自最後一筆年度資料之後；未涵蓋：有儲存資料的缺期與畫面）
- DisplayTest.test_a_damaged_daily_file_costs_only_its_rows → `test_data_daily_static.py::EmptyStateTest.test_an_unfit_daily_file_is_named_and_an_empty_one_is_not`（只含表頭、資料夾、超長三種；未涵蓋：壞列、其他資料照用、畫面）
- DisplayTest.test_continuing_rows_are_calculated_with_and_marked → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（靜態：`extend` 只取連續列；未涵蓋：實際續接與畫面標示）
- DisplayTest.test_a_row_after_a_gap_is_shown_but_not_calculated_with → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（靜態：`extend` 遇不連續即停；未涵蓋：實際續接與畫面標示）
- CommandTest.test_neither_source_stops_the_other → `test_data_daily_static.py::SourceTest.test_the_command_line_keeps_the_two_sources_apart`（靜態；未涵蓋：兩來源各種結果的結束碼）
- CommandTest.test_a_broken_log_or_file_never_holds_up_the_yearly_files → `test_data_daily_static.py::SourceTest.test_the_command_line_keeps_the_two_sources_apart`（靜態；未涵蓋：任何損壞情形下的實跑）
- CommandTest.test_status_exits_non_zero_for_an_old_gap → `test_data_daily_static.py::SourceTest.test_the_command_line_keeps_the_two_sources_apart`（另 靜態：`test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`；未涵蓋：有儲存資料的舊缺期）
- CommandTest.test_a_repeat_asks_only_the_daily_page → `test_data_daily_static.py::SourceTest.test_the_command_line_keeps_the_two_sources_apart`（靜態：`--retry` 不問年度檔；未涵蓋：實跑）
- CommandTest.test_due_and_status_follow_the_daily_page → `test_data_due_static.py::EmptyDataTest.test_the_command_line_and_the_run_record`（只含空資料；另 `test_data_daily_static.py::EmptyStateTest.test_status_names_a_stop_until_it_is_resumed`；未涵蓋：結束碼 6、讀到列之後的狀態）
- CommandTest.test_status_names_a_damaged_daily_file → `test_data_daily_static.py::EmptyStateTest.test_an_unfit_daily_file_is_named_and_an_empty_one_is_not`（只有超長（全零）一種；未涵蓋：無法解讀的內容）
- CommandTest.test_a_draw_first_shown_at_the_fourth_read_is_stored → `test_data_due_static.py::ScheduleTest.test_the_wakes_are_the_due_time_and_the_read_hours_after_it`（喚醒時刻；未涵蓋：第四次讀取入庫）
- CommandTest.test_restarts_add_no_reads_and_four_are_all → `test_data_due_static.py::ScheduleTest.test_the_wakes_are_the_due_time_and_the_read_hours_after_it`（另 靜態：`test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`；未涵蓋：重啟不增加讀取的實跑）
- CommandTest.test_status_reports_only_when_no_read_is_left → `test_data_daily_static.py::SourceTest.test_the_command_line_keeps_the_two_sources_apart`（靜態；未涵蓋：實際讀取用盡前後）

## frozen_g8_test_data_daily.py
防護：第一輪新增的檢查（原版保存）：每日來源解析、異常整頁拒絕、讀取次數與間隔、續接判定、與年度資料比對、停讀
產品檔：src/lotto_studio/data/daily.py, src/lotto_studio/data/routine.py, src/lotto_studio/data/due.py, src/lotto_studio/data/quality.py, src/lotto_studio/data/snapshot.py, src/lotto_studio/data/fetch.py, src/lotto_studio/data/robots.py, src/lotto_studio/data/publish.py, src/lotto_studio/data/bundle.py, src/lotto_studio/ui/local_data.py, src/lotto_studio/ui/health_view.py, scripts/data_cli.py
替代方式（擬，未執行）：NAS 存下的真實回應（不進儲存庫）離線重放解析與比對；讀取次數以 NAS 日誌觀察；存取拒絕與停讀在 tests/unit 有部分直接檢查
### 未驗：未執行；發布阻擋
- FileTest.test_the_snapshot_holds_the_daily_folder_and_log
- FileTest.test_a_stop_is_shown
### 未驗（部分替代，T-87）：原檢查未通過；所列新檢查只涵蓋一部分；發布阻擋
- PageTest.test_a_page_that_is_not_the_result_page_stops_and_stores_nothing → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（靜態；另 `test_data_daily_static.py::SourceTest.test_nothing_rejected_is_swallowed`；未涵蓋：任何非結果頁實際被拒）
- PageTest.test_nothing_is_asked_without_data_to_check_against → `test_data_daily_static.py::EmptyStateTest.test_without_data_nothing_is_asked_or_logged`（另 靜態：`test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`；未涵蓋：到期且可讀時因無資料而停的實跑）
- AccessTest.test_a_requested_wait_is_logged → `test_data_daily_static.py::SourceTest.test_the_guards_are_there_and_in_order`（靜態；未涵蓋：伺服器要求等候的實跑）
- FileTest.test_an_unfit_file_is_named_and_not_used → `test_data_daily_static.py::EmptyStateTest.test_an_unfit_daily_file_is_named_and_an_empty_one_is_not`（只含表頭與超長（全零）；未涵蓋：無法解讀的內容）
- CommandTest.test_status_names_a_stop_until_it_is_resumed → `test_data_daily_static.py::EmptyStateTest.test_status_names_a_stop_until_it_is_resumed`（停止由產品函式寫入；未涵蓋：停止由拒絕回應觸發）

## frozen_test_data_due.py
防護：缺期與過期判定、排程抓取時點、例外檔、退避與停抓
產品檔：src/lotto_studio/data/due.py, src/lotto_studio/data/routine.py, src/lotto_studio/data/schedule.py, src/lotto_studio/data/update.py, src/lotto_studio/data/runs.py, src/lotto_studio/data/fetch.py, scripts/data_cli.py
替代方式（擬，未執行）：以官方公告的真實開獎日與真實儲存資料在擁有者端核對；時點計算另以靜態不變量檢查
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- OfficialLayoutTest.test_single_source_matches_the_acceptance_tool
### 未驗：未執行；發布阻擋
- OfficialLayoutTest.test_update_imports_without_a_plan_file
- OfficialLayoutTest.test_rate_limit_is_not_retried
- PartialImportTest.test_one_bad_year_is_reported_and_the_others_are_stored
- PartialImportTest.test_failure_record_clears_once_the_year_imports
- PartialImportTest.test_unexpected_error_withholds_details
- PartialImportTest.test_nas_snapshots_after_a_partial_import
- RetryAfterTest.test_header_forms
- RetryAfterTest.test_fetcher_keeps_the_requested_wait
- RetryAfterTest.test_longer_than_the_retry_delay_is_not_retried
- RetryAfterTest.test_nas_stops_after_one_request_set
- YearIndexTest.test_link_of_the_asked_year
- NewYearTest.test_the_agency_supplies_the_new_year
- NewYearTest.test_without_an_answer_the_known_years_still_come_in
- NewYearTest.test_a_refusal_is_kept_when_the_other_site_fails_too
- NewYearTest.test_probe_reports_the_agency_without_saving
- NewYearTest.test_the_slow_agency_gets_more_time_and_only_the_agency
- NewYearTest.test_robots_rules_of_the_agency_are_obeyed
- NewYearTest.test_asked_only_when_needed
- NewYearTest.test_old_year_is_fetched_until_its_last_draw_is_in
- RequestHoldTest.test_403_waits_for_the_next_period_across_restarts
- RequestHoldTest.test_every_refusal_status_holds_like_a_403
- RequestHoldTest.test_a_long_retry_after_is_waited_out_in_full
- RequestHoldTest.test_a_retry_after_shorter_than_the_period_keeps_the_403_hold
- RequestHoldTest.test_unreadable_wait_holds_and_other_failures_do_not
- RequestHoldTest.test_added_draw_and_nas_settings_set_the_next_period
- RequestHoldTest.test_bad_exceptions_file_does_not_lose_the_hold
- RequestHoldTest.test_unreadable_hold_file_requests_nothing
- RequestHoldTest.test_scheduled_wakes_after_a_403
### 已有替代（可執行）：T-87 改用不含虛構輸入的新檢查（待 L-A07 核證）
- FixedScheduleTest.test_the_setting_does_not_verify_any_date → `test_data_due_static.py::ScheduleTest.test_the_setting_does_not_verify_any_date`
- FixedScheduleTest.test_update_moments_are_those_of_the_ruling → `test_data_due_static.py::ScheduleTest.test_the_setting_gives_the_update_moments_of_the_ruling`
- OverdueTest.test_no_data_and_bad_settings → `test_data_due_static.py::EmptyDataTest.test_no_data_and_bad_settings`
- OverdueTest.test_report_uses_the_registered_calendars → `test_data_due_static.py::EmptyDataTest.test_the_report_uses_the_registered_calendars`
- RetryTest.test_wrong_code_is_reported_even_when_nothing_is_due → `test_data_due_static.py::SettingsTest.test_wrong_code_is_refused_before_anything_is_asked`
- RetryTest.test_settings_have_hard_limits → `test_data_due_static.py::SettingsTest.test_settings_have_hard_limits`
### 未驗（部分替代，T-87）：原檢查未通過；所列新檢查只涵蓋一部分；發布阻擋
- FixedScheduleTest.test_a_week_of_daily_wakes_fetches_on_four_days → `test_data_due_static.py::ScheduleTest.test_in_a_week_without_rules_something_falls_due_on_four_days`（到期時刻落在四天；未涵蓋：有儲存資料時每日喚醒只抓四天）
- FixedScheduleTest.test_official_calendar_outranks_the_setting → `test_data_due_static.py::ScheduleTest.test_the_official_verdict_outranks_the_setting`（公告加開日與開辦前日期；另 靜態：`test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`；未涵蓋：行事曆的停開欄位（產品目前無停開日））
- FixedScheduleTest.test_hand_entered_postponement_and_bad_file → `test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`（靜態：人工增刪優先；未涵蓋：例外檔讀取、壞檔拒絕、延期實跑）
- FixedScheduleTest.test_status_reports_failures_and_late_draws → `test_data_due_static.py::EmptyDataTest.test_the_command_line_and_the_run_record`（只有從未執行與空資料過期；未涵蓋：失敗、拒絕、紀錄損壞的回報）
- OverdueTest.test_due_only_after_draw_time_plus_delay → `test_data_due_static.py::EmptyDataTest.test_due_only_from_draw_time_plus_delay`（空資料狀態；未涵蓋：有儲存資料時的 OK／STALE 轉換）
- OverdueTest.test_older_misses_are_listed_but_not_fresh → `test_data_due_static.py::EmptyDataTest.test_the_report_uses_the_registered_calendars`（空資料狀態（含 24 小時外不算新缺）；未涵蓋：有儲存資料的多期缺漏）
- OverdueTest.test_inner_miss_added_and_cancelled_days → `test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`（靜態；未涵蓋：中間缺期、加開與停開的實跑）
- OverdueTest.test_old_data_is_checked_from_its_last_row → `test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`（靜態；未涵蓋：舊資料起日的實跑）
- OverdueTest.test_unverified_days_are_reported_not_guessed → `test_data_due_static.py::EmptyDataTest.test_days_no_rule_judges_are_reported_not_guessed`（空資料狀態；未涵蓋：有儲存資料時只回 SCHEDULE_UNVERIFIED）
- OverdueTest.test_cli_exit_code → `test_data_due_static.py::EmptyDataTest.test_the_command_line_and_the_run_record`（結束碼 5 與 1；未涵蓋：結束碼 0、3）
- RetryTest.test_bounded_retries_while_a_due_draw_is_missing → `test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`（靜態；未涵蓋：重試次數與間隔實跑）
- RetryTest.test_runs_only_when_something_is_due_or_the_check_fails → `test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`（靜態；未涵蓋：各檢查結果下是否執行的實跑）
- RetryTest.test_refusal_is_never_retried → `test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`（靜態；未涵蓋：拒絕結束碼的實跑）
- RetryTest.test_timeout_counts_as_a_failure → `test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`（靜態；未涵蓋：逾時的實跑）
- RetryTest.test_stops_before_the_next_scheduled_run → `test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`（靜態；未涵蓋：截止時間的實跑）
- RetryTest.test_guard_counts_every_command_timeout → `test_data_due_static.py::SourceTest.test_the_rules_are_there_and_in_order`（靜態；未涵蓋：各指令耗盡時限的實跑）

## frozen_g8_test_data_due.py
防護：第一輪新增的檢查（原版保存）：缺期與過期判定、排程抓取時點、例外檔、退避與停抓
產品檔：src/lotto_studio/data/due.py, src/lotto_studio/data/routine.py, src/lotto_studio/data/schedule.py, src/lotto_studio/data/update.py, src/lotto_studio/data/runs.py, src/lotto_studio/data/fetch.py, scripts/data_cli.py
替代方式（擬，未執行）：以官方公告的真實開獎日與真實儲存資料在擁有者端核對；時點計算另以靜態不變量檢查
### 未驗：未執行；發布阻擋
- RequestHoldTest.test_nas_settings_set_the_next_period

## frozen_test_data_github_store.py
防護：儲存端只收已清查的包、傳輸許可未開時拒絕、版本下限、中斷後回復
產品檔：src/lotto_studio/data/githubstore.py, src/lotto_studio/data/blobstore.py, src/lotto_studio/data/publish.py, src/lotto_studio/data/reader.py, src/lotto_studio/data/bundle.py, deploy/nas/compose.yml
替代方式（擬，未執行）：NAS 以真實資料對私有儲存端實際發布與取回；許可拒絕以真實資料列在 NAS 觀察
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- StoreTest.test_host_is_fixed_and_settings_are_checked_before_any_request
- NasPublishTest.test_publishing_needs_only_what_the_nas_installs
- ComposeTest.test_publish_settings_are_optional_and_hold_no_value
### 未驗：未執行；發布阻擋
- StoreTest.test_request_headers
- StoreTest.test_bounded_retry_with_backoff_and_retry_after
- StoreTest.test_a_long_wait_or_a_refusal_is_not_retried
- StoreTest.test_no_answer_and_half_an_answer
- StoreTest.test_a_redirect_is_never_followed
- StoreTest.test_writer_creates_then_updates_one_file
- StoreTest.test_writer_refetches_once_on_a_conflict
- StoreTest.test_writer_refuses_a_repository_that_is_not_private
- StoreTest.test_writer_refuses_the_public_code_repository
- EndToEndTest.test_publish_then_a_browser_brings_it
- FloorTest.test_it_only_moves_forward_across_threads
- FloorTest.test_a_minimum_before_any_bundle_is_refused
- PublishTest.test_refused_while_transfer_is_not_authorised
- PublishTest.test_unchanged_data_is_not_sent_again
- PublishTest.test_a_failure_is_reported_without_secrets_and_sent_again
- PublishTest.test_a_source_outside_a_non_empty_allow_list_is_a_failure
- PublishTest.test_a_run_killed_while_sending_is_sent_again
- PublishTest.test_a_published_bundle_can_be_restored
- PublishTest.test_another_target_is_not_unchanged
- NasPublishTest.test_publish_runs_only_when_configured_and_a_refusal_is_no_failure
- NasPublishTest.test_a_day_with_nothing_due_repeats_only_the_publish

## frozen_test_data_nas.py
防護：快照、版本、鎖、損毀偵測、raw 只增不改
產品檔：src/lotto_studio/data/snapshot.py, src/lotto_studio/data/lock.py, src/lotto_studio/data/store.py, src/lotto_studio/data/draws.py, scripts/data_cli.py, deploy/nas/compose.yml
替代方式（擬，未執行）：NAS 以真實資料建立快照並 verify；逐列雜湊的損毀分支用靜態檢查
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- LockTest.test_second_holder_times_out_then_succeeds
- LockTest.test_killed_holder_leaves_no_stale_lock
- WindowsBranchTest.test_no_other_unix_only_import
- ComposeTest.test_isolation_and_pins
- ComposeTest.test_data_packages_are_closed_under_dependencies
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- LockTest.test_cli_refuses_a_locked_directory
- ComposeTest.test_data_requirements_keep_their_hashes
### 未驗：未執行；發布阻擋
- WindowsBranchTest.test_lock_excludes_times_out_and_releases
- WindowsBranchTest.test_write_command_runs_without_fcntl
- WindowsBranchTest.test_snapshot_leaves_files_writable
- SnapshotTest.test_create_verify_and_versioning
- SnapshotTest.test_damage_is_reported
- SnapshotTest.test_restore_and_drill
- SnapshotTest.test_cli_snapshot_and_damaged_raw
- NasRunTest.test_next_run
- NasRunTest.test_snapshot_only_after_a_good_update
- NasRunTest.test_unpinned_or_changed_code_is_refused

## frozen_test_data_official_format.py
防護：官方年度檔版面異常整檔拒絕、期號位數、欄位不位移
產品檔：src/lotto_studio/data/draws.py, src/lotto_studio/data/archive.py
替代方式（擬，未執行）：真實檔案在擁有者端匯入並核對列數與雜湊；需要改壞資料列才能觸發的分支，真實資料做不到，只能靜態檢查或維持未驗
### 未驗：未執行；發布阻擋
- PaddedRowTest.test_trailing_empty_cells_do_not_shift_columns
- PaddedRowTest.test_value_beyond_the_header_is_rejected
- PaddedRowTest.test_nine_digit_period_is_unchanged
- PaddedRowTest.test_other_eight_digit_periods_are_rejected
- PaddedRowTest.test_value_under_a_blank_header_is_rejected
- PaddedRowTest.test_header_only_and_empty_files
- MemberNameTest.test_big5_name_without_utf8_flag
- MemberNameTest.test_utf8_flagged_name_is_kept
- MemberNameTest.test_unsafe_name_is_still_refused

## frozen_g8_test_data_official_format.py
防護：第一輪新增的檢查（原版保存）：官方年度檔版面異常整檔拒絕、期號位數、欄位不位移
產品檔：src/lotto_studio/data/draws.py, src/lotto_studio/data/archive.py
替代方式（擬，未執行）：真實檔案在擁有者端匯入並核對列數與雜湊；需要改壞資料列才能觸發的分支，真實資料做不到，只能靜態檢查或維持未驗
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- CellShapeTest.test_header_only_and_empty_files

## frozen_test_data_pipeline.py
防護：資料完整性、整檔拒絕、缺期、來源衝突隔離、歷史不覆寫、冪等匯入、權利標記
產品檔：src/lotto_studio/data/draws.py, src/lotto_studio/data/store.py, src/lotto_studio/data/quality.py, src/lotto_studio/data/schedule.py, src/lotto_studio/data/update.py, src/lotto_studio/data/provenance.py, src/lotto_studio/data/index.py, src/lotto_studio/data/download.py, src/lotto_studio/data/fetch.py, src/lotto_studio/data/layout.py, src/lotto_studio/data/archive.py, scripts/data_cli.py
替代方式（擬，未執行）：真實檔案在擁有者端匯入並核對列數與雜湊；需要改壞資料列才能觸發的分支，真實資料做不到，只能靜態檢查或維持未驗
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- NoRedistributionTest.test_no_source_allows_redistribution
- OfficialCalendarTest.test_announced_period_numbers_are_reproduced
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- NoRedistributionTest.test_app_does_not_read_the_data_layer
- DrawTest.test_no_default_mapping
- DataDirTest.test_repository_paths
- DataDirTest.test_cli_refuses_before_writing
- NoRedistributionTest.test_repository_refuses_data_files
### 未驗：未執行；發布阻擋
- DrawTest.test_sorted_and_hash_round_trip
- DrawTest.test_invalid_rows_reject_whole_import
- DrawTest.test_second_zone_rules_and_missing_extra
- DrawTest.test_roc_date_and_health_status
- DrawTest.test_gaps
- IndexTest.test_hosts_classified
- IndexTest.test_json_copy
- IndexTest.test_bad_input
- FetchTest.test_403_stops_after_one_call
- FetchTest.test_reset_backs_off_and_gives_up
- FetchTest.test_unauthorised_hosts
- CompletenessTest.test_truncated_is_retried_then_fails
- CompletenessTest.test_complete_bodies_pass
- CompletenessTest.test_unverifiable_length_fails
- CompletenessTest.test_truncated_index_writes_nothing
- GapTest.test_leading_gap
- GapTest.test_launch_period_need_not_be_sequence_one
- GapTest.test_bad_first_period_rejected
- TransferEncodingTest.test_exact_chunked_in_any_case
- TransferEncodingTest.test_other_values_rejected_even_with_length
- QuarantineTest.test_reimport_is_idempotent
- QuarantineTest.test_conflict_is_isolated_and_stays_isolated
- QuarantineTest.test_second_source_corroborates
- QuarantineTest.test_unofficial_or_unregistered_alone_is_blocked
- QuarantineTest.test_real_registry
- QuarantineTest.test_two_periods_on_one_date
- BoundaryTest.test_uncovered_calendar_is_unverified
- BoundaryTest.test_verified_boundary_joins_segments
- BoundaryTest.test_scheduled_draw_in_between_or_uncovered_splits
- BoundaryTest.test_cancelled_draw_is_not_expected
- BoundaryTest.test_year_count_mismatch_is_unverified
- BoundaryTest.test_inner_gap_splits_segments
- ArchiveTest.test_reads_members
- ArchiveTest.test_rejects_unsafe_or_broken
- ArchiveTest.test_size_limit
- DownloadTest.test_missing_robots_allows_and_second_run_keeps
- DownloadTest.test_a_year_handed_over_by_the_owner_is_not_fetched_again
- DownloadTest.test_refusal_or_server_error_downloads_nothing
- DownloadTest.test_cdn_path_scope
- RobotsTest.test_cases_the_standard_library_lets_through
- RobotsTest.test_longest_match_tie_and_anchor
- RobotsTest.test_groups
- RobotsTest.test_unreadable_is_refused
- RobotsTest.test_crawl_delay
- RobotsTest.test_many_wildcards_finish
- HostAndArchiveBindingTest.test_every_host_is_checked_before_any_file
- HostAndArchiveBindingTest.test_damaged_lzma_and_bzip2
- HostAndArchiveBindingTest.test_official_id_needs_a_download_record
- HostAndArchiveBindingTest.test_years_refused_without_confirmation
- OwnerSuppliedTest.test_register_then_import
- OwnerSuppliedTest.test_record_without_decision_is_not_bound
- OwnerSuppliedTest.test_health_lists_owner_supplied_rows
- OwnerSuppliedTest.test_flag_url_and_content_are_required
- OwnerSuppliedTest.test_same_origin_is_not_a_second_source
- RightsMarkerTest.test_manifest_marks_unverified_sources
- RightsMarkerTest.test_marker_survives_when_everything_is_quarantined
- OfficialCalendarTest.test_coverage
- OfficialCalendarTest.test_2027_lunar_new_year
- UpdateTest.test_incremental_and_idempotent
- UpdateTest.test_gap_year_is_fetched_again
- UpdateTest.test_failed_import_is_retried
- UpdateTest.test_bad_plan_or_no_match
- UpdateTest.test_deleted_observations_are_imported_again
- UpdateTest.test_wrong_plan_types_are_logged_before_going_online
- UpdateTest.test_cli_logs_and_stops
- StoreTest.test_raw_snapshot_and_manifest

## frozen_g8_test_data_pipeline.py
防護：第一輪新增的檢查（原版保存）：資料完整性、整檔拒絕、缺期、來源衝突隔離、歷史不覆寫、冪等匯入、權利標記
產品檔：src/lotto_studio/data/draws.py, src/lotto_studio/data/store.py, src/lotto_studio/data/quality.py, src/lotto_studio/data/schedule.py, src/lotto_studio/data/update.py, src/lotto_studio/data/provenance.py, src/lotto_studio/data/index.py, src/lotto_studio/data/download.py, src/lotto_studio/data/fetch.py, src/lotto_studio/data/layout.py, src/lotto_studio/data/archive.py, scripts/data_cli.py
替代方式（擬，未執行）：真實檔案在擁有者端匯入並核對列數與雜湊；需要改壞資料列才能觸發的分支，真實資料做不到，只能靜態檢查或維持未驗
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- DrawTest.test_canonical_header_only
- RegistryTest.test_real_registry
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- DrawTest.test_empty_data_is_refused
- DrawTest.test_gaps_are_unknown_without_periods
### 未驗：未執行；發布阻擋
- OwnerSuppliedTest.test_register_then_hand_to_the_import
- UpdateTest.test_every_stored_file_is_imported_on_every_run
