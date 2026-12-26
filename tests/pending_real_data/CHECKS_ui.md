# 待驗檢查清單（ui）

說明與規則見 [README](README.md)。本檔列出的「未驗」全部未通過，不得寫成已驗證。

## frozen_test_ui_analysis.py
防護：畫面顯示的實測值與引擎判定一致（含歷史條件）
產品檔：src/lotto_studio/ui/analysis.py, src/lotto_studio/ui/charts.py, src/lotto_studio/engine/filters.py, src/lotto_studio/engine/context.py
替代方式（擬，未執行）：擁有者私人電腦或 NAS 以真實歷史區段跑同一性質（verify_ticket、零重疊、放寬與鎖定紀錄）；不需歷史的部分用精確組合比對
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- BoardTest.test_every_row_keeps_its_height_after_the_padding_streamlit_adds
- AnalyseTest.test_states_and_values_of_a_relaxed_result
- AnalyseTest.test_nothing_to_analyse_without_tickets
- AnalyseTest.test_coverage_counts_shared_numbers
### 未驗：未執行；發布阻擋
- MeasureTest.test_values_agree_with_the_engine_on_every_condition
- MeasureTest.test_weighted_numbers_are_counted_apart

## frozen_test_ui_app.py
防護：手動上期號碼、設定保存、手動對獎與分頁
產品檔：streamlit_app.py, src/lotto_studio/ui/app.py, src/lotto_studio/ui/pages.py, src/lotto_studio/ui/texts.py, src/lotto_studio/ui/messages.py, src/lotto_studio/ui/widgets.py, src/lotto_studio/ui/limits.py, src/lotto_studio/ui/panel.py, src/lotto_studio/ui/results.py, src/lotto_studio/ui/prize.py, src/lotto_studio/ui/prize_view.py, src/lotto_studio/ui/records_view.py, src/lotto_studio/ui/selection.py, src/lotto_studio/ui/profile.py, src/lotto_studio/ui/profile_view.py
替代方式（擬，未執行）：擁有者私人電腦以真實資料開啟各頁人工核對（含缺期、過期、衝突的實際狀態）；不需資料的部分用靜態檢查
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- AppTestCase.test_loads_with_defaults
- AppTestCase.test_phone_buttons_are_tall_enough
- AppTestCase.test_defaults_without_data_suspend_and_say_so
- AppTestCase.test_locked_condition_without_data_stops_the_request
- AppTestCase.test_saved_records_and_settings_survive_page_switches
- AppTestCase.test_ticket_cap_follows_the_switches
- AppTestCase.test_partial_result_shows_numbers_count_and_reason
- AppTestCase.test_unproven_shortfall_is_reported_as_unproven
- AppTestCase.test_relaxation_log_is_above_numbers_and_apart_from_suspensions
- AppTestCase.test_strict_mode_without_solution_shows_no_numbers
- AppTestCase.test_size_ratio_choices
- AppTestCase.test_custom_window_and_order_reach_the_request
- AppTestCase.test_no_generation_or_counting_without_a_button
- AppTestCase.test_every_parameter_is_on_the_page_and_none_is_collapsed
- AppTestCase.test_untouched_settings_are_the_engine_defaults
- AppTestCase.test_card_states_follow_the_settings_without_solving
- AppTestCase.test_result_reports_time_nodes_and_coverage
- AppTestCase.test_values_carry_the_ticket_number
- AppTestCase.test_disabled_condition_shows_locked_out_controls
- AppTestCase.test_other_pages_have_no_figures
### 未驗：未執行；發布阻擋
- AppTestCase.test_manual_previous_draw_is_used_and_labelled
- AppTestCase.test_partial_previous_draw_is_refused_with_a_reason
- AppTestCase.test_settings_are_restored_but_not_the_typed_draw_and_seed
- AppTestCase.test_prize_check_uses_only_typed_numbers
- AppTestCase.test_prize_tier_needs_a_verified_period
- AppTestCase.test_prize_table_is_paged

## frozen_test_ui_attribution.py
防護：資料來源與授權標示、版本證據、惡意來源名稱
產品檔：src/lotto_studio/ui/attribution.py, src/lotto_studio/ui/local_data.py
替代方式（擬，未執行）：擁有者私人電腦以真實資料開啟各頁人工核對（含缺期、過期、衝突的實際狀態）；不需資料的部分用靜態檢查
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- ManifestTest.test_recorded_files_and_link_list
- ManifestTest.test_records_in_another_format_are_left_out
- ManifestTest.test_no_manifest_and_unreadable_manifest
### 未驗：未執行；發布阻擋
- ManifestTest.test_import_times_in_another_format_are_not_shown
- ViewsTest.test_every_view_carries_the_statement
- ViewsTest.test_direct_download_shows_retrieval_time_and_version_evidence
- ViewsTest.test_other_sources_do_not_get_the_attribution
- ViewsTest.test_mixed_sources_and_hostile_source_name

## frozen_test_ui_backtest.py
防護：回測頁：按鈕啟動、上限、結果與一般回測一致、偷看標示
產品檔：src/lotto_studio/ui/backtest_view.py, src/lotto_studio/ui/local_data.py, src/lotto_studio/backtest/walk.py, src/lotto_studio/backtest/baseline.py
T-59（回測基準改精確計算）後：原檔使用的 `decidable`、`simulation_runs`、`assess(seed=…)` 與 `simulation` 欄位已移除，回復原檔前須先改寫介面呼叫。`test_too_few_runs_is_not_reported_as_within_chance` 的同名版改驗「精確分布沒有模擬次數造成的解析下限」，模擬次數上下限的斷言已無對象；仍列部分未驗。
替代方式（擬，未執行）：擁有者私人電腦以真實資料開啟各頁人工核對（含缺期、過期、衝突的實際狀態）；不需資料的部分用靜態檢查
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- BacktestPageTest.test_too_few_runs_is_not_reported_as_within_chance
- BacktestPageTest.test_nothing_without_usable_data
### 未驗：未執行；發布阻擋
- BacktestPageTest.test_random_control_runs_only_on_the_button_and_is_capped
- BacktestPageTest.test_engine_matches_a_plain_walk_and_saved_settings_are_used
- BacktestPageTest.test_verified_tier_table_rows_and_rejected_settings
- BacktestPageTest.test_time_budget_keeps_the_finished_periods
- BacktestPageTest.test_peeking_strategy_is_flagged_with_many_compared_settings

## frozen_test_ui_batch_prize.py
防護：批次對獎逐期級距、未驗證與缺號分開計、分頁
產品檔：src/lotto_studio/ui/batch_prize.py, src/lotto_studio/ui/batch_view.py, src/lotto_studio/ui/local_data.py, src/lotto_studio/domain/prizes.py
替代方式（擬，未執行）：擁有者私人電腦以真實資料開啟各頁人工核對（含缺期、過期、衝突的實際狀態）；不需資料的部分用靜態檢查
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- CompareTest.test_empty_input_is_refused
- BatchPageTest.test_single_draw_entry_stays_the_default
### 未驗：未執行；發布阻擋
- CompareTest.test_agrees_with_the_single_draw_check
- CompareTest.test_counts_keep_unverified_and_missing_periods_apart
- CompareTest.test_each_period_is_counted_under_its_own_table
- CompareTest.test_detail_keeps_every_named_tier
- BatchPageTest.test_range_counts_and_pages
- BatchPageTest.test_verified_periods_show_tiers_and_data_changes_reset_the_range
- BatchPageTest.test_no_records_and_no_usable_data

## frozen_test_ui_corroborated.py
防護：併段年份在各頁明白標示
產品檔：src/lotto_studio/ui/local_data.py, src/lotto_studio/ui/health_view.py, src/lotto_studio/ui/pages.py, src/lotto_studio/data/quality.py
替代方式（擬，未執行）：擁有者私人電腦以真實資料開啟各頁人工核對（含缺期、過期、衝突的實際狀態）；不需資料的部分用靜態檢查
### 未驗：未執行；發布阻擋
- CorroboratedTest.test_loader_keeps_only_boundaries_inside_the_segment
- CorroboratedTest.test_pages_that_use_the_history_say_so
- CorroboratedTest.test_health_page_separates_corroborated_years

## frozen_test_ui_health.py
防護：資料健康頁：缺期、隔離、衝突、分段、歸屬
產品檔：src/lotto_studio/ui/health_view.py, src/lotto_studio/ui/local_data.py, src/lotto_studio/data/quality.py
替代方式（擬，未執行）：擁有者私人電腦以真實資料開啟各頁人工核對（含缺期、過期、衝突的實際狀態）；不需資料的部分用靜態檢查
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- HealthLoaderTest.test_problems_carry_nothing_else
- HealthPageTest.test_no_figures_without_usable_data
### 未驗：未執行；發布阻擋
- HealthLoaderTest.test_report_fields
- HealthLoaderTest.test_report_without_any_verified_segment
- HealthLoaderTest.test_report_when_everything_is_quarantined
- HealthPageTest.test_status_gaps_conflicts_and_segments
- HealthPageTest.test_attribution_for_dataset_72921

## frozen_test_ui_local_data.py
防護：只用最新合格段、不寫入、過期與衝突標示、下載內容不含開獎資料
產品檔：src/lotto_studio/ui/local_data.py, src/lotto_studio/ui/selection.py, src/lotto_studio/data/quality.py
替代方式（擬，未執行）：擁有者私人電腦以真實資料開啟各頁人工核對（含缺期、過期、衝突的實際狀態）；不需資料的部分用靜態檢查
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- LoaderTest.test_unset_variable_looks_nowhere
- LoaderTest.test_only_a_loopback_server_reads_the_data
- LoaderTest.test_missing_directory_and_file
- LoaderTest.test_read_errors_do_not_escape
- LoaderTest.test_short_history_message_does_not_claim_there_is_no_data
- AppTestWithLocalData.test_bad_data_is_a_warning_not_an_error
- AppTestWithLocalData.test_server_open_to_other_machines_loads_nothing
- AppTestWithLocalData.test_unset_variable_keeps_the_public_app_unchanged
### 未驗：未執行；發布阻擋
- LoaderTest.test_latest_segment_only_and_nothing_written
- LoaderTest.test_recent_data_is_not_stale_and_missing_extra_stays_missing
- LoaderTest.test_conflicting_later_period_is_flagged
- LoaderTest.test_damaged_files
- LoaderTest.test_no_verified_segment
- LoaderTest.test_downloads_hold_no_draw_data
- AppTestWithLocalData.test_history_reaches_selection_and_pass_counts

## frozen_test_ui_prize.py
防護：單期對獎命中與特別號計算、期號判定
產品檔：src/lotto_studio/ui/prize.py, src/lotto_studio/ui/prize_view.py, src/lotto_studio/domain/prizes.py
替代方式（擬，未執行）：以真實開獎期在擁有者端對照官方獎號人工核對；命中計算用精確組合或靜態檢查
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- TierTest.test_period_format
- TierTest.test_a_mistyped_future_year_is_refused
- TierTest.test_verified_periods_name_the_tier
- TierTest.test_rule_notes_show_the_edition_and_the_last_check
- TierTest.test_no_tickets
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- TierTest.test_boundaries_and_unverified_reasons
### 未驗：未執行；發布阻擋
- PrizeTest.test_lotto_counts_hits_and_special
- PrizeTest.test_power_counts_hits_and_second_zone
- PrizeTest.test_no_records
- PrizeTest.test_incomplete_or_illegal_draw_is_refused

## frozen_test_ui_records.py
防護：紀錄匯出匯入
產品檔：src/lotto_studio/ui/records.py, src/lotto_studio/ui/records_view.py
替代方式（擬，未執行）：原檢查用引擎產生的候選票；縮減版仍執行，差異待稽核
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- RecordsTest.test_old_settings_are_refused_with_a_reason
- RecordsTest.test_bad_rows_are_reported_and_good_rows_kept
- RecordsTest.test_formula_injection_is_rejected_and_neutralised
- RecordsTest.test_file_level_limits
- RecordsTest.test_bad_json_records
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- RecordsTest.test_round_trips
- RecordsTest.test_settings_keep_the_relax_order
- RecordsTest.test_full_session_stays_importable

## frozen_test_ui_remote_data.py
防護：雲端版顯示與本機一致、存取結束即清除、版本下限
產品檔：src/lotto_studio/ui/remote.py, src/lotto_studio/ui/local_data.py, src/lotto_studio/ui/remote.js, src/lotto_studio/data/reader.py, src/lotto_studio/data/bundle.py
替代方式（擬，未執行）：正式部署以真實加密包實測（傳輸須先獲許可）
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- ScriptTest.test_one_host_and_nothing_loaded_from_elsewhere
- ScriptTest.test_messages_hold_no_token_or_key
- ScriptTest.test_both_sides_agree
- ScriptTest.test_the_key_is_kept_only_as_one_that_decrypts_and_cannot_be_exported
- ScriptTest.test_a_token_that_can_write_is_never_kept_and_an_unclear_one_is_marked
- ScriptTest.test_ids_the_script_looks_for_are_in_the_page
- GuidanceTest.test_every_refusal_says_what_to_do_without_repeating_the_reason
- GuidanceTest.test_the_form_tells_where_the_secrets_are_and_promises_nothing
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- RemoteTest.test_a_visitor_without_a_bundle_sees_none_on_any_page
- RemoteTest.test_the_local_directory_is_not_a_fallback
- ReceiveTest.test_forged_messages
- ReceiveTest.test_an_oversized_text_is_not_decoded
- ReceiveTest.test_messages_that_say_nothing
- ReceiveTest.test_the_claimed_delay_is_only_shown
- ReceiveTest.test_replay
- ReceiveTest.test_sessions_do_not_see_each_other
- ReceiveTest.test_twelve_hours_at_most
- ReceiveTest.test_a_refused_bundle_is_remembered_so_that_it_is_not_sent_again
- SettingsTest.test_all_three_settings_or_nothing
- SettingsTest.test_a_secret_left_in_the_settings_stops_it
- SettingsTest.test_unset_or_blank_is_local_mode
- SettingsTest.test_nothing_private_is_shown_or_logged
### 未驗：未執行；發布阻擋
- RemoteTest.test_same_pages_as_with_local_data_and_nothing_is_stored
- RemoteTest.test_when_access_ends_the_draws_and_their_results_go
- RemoteTest.test_a_real_pass_ratio_entry_is_dropped_when_access_ends

## frozen_test_ui_stats.py
防護：特別號面板參數獨立
產品檔：src/lotto_studio/ui/stats_view.py
替代方式（擬，未執行）：擁有者私人電腦以真實資料開啟各頁人工核對（含缺期、過期、衝突的實際狀態）；不需資料的部分用靜態檢查
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- ExtraPanelTest.test_without_data_no_figures
### 未驗：未執行；發布阻擋
- ExtraPanelTest.test_parameters_are_independent

## frozen_test_ui_stats_page.py
防護：統計頁期數選擇、排名、樣本與截止期
產品檔：src/lotto_studio/ui/stats_view.py, src/lotto_studio/ui/main_stats_view.py, src/lotto_studio/ui/local_data.py
替代方式（擬，未執行）：擁有者私人電腦以真實資料開啟各頁人工核對（含缺期、過期、衝突的實際狀態）；不需資料的部分用靜態檢查
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- StatisticsPageTest.test_no_figures_without_usable_data
### 未驗：未執行；發布阻擋
- StatisticsPageTest.test_window_choices_and_rankings
- StatisticsPageTest.test_segment_figures_with_sample_and_cutoff
- StatisticsPageTest.test_second_game_panel_and_zones

## frozen_test_ui_update_overview.py
防護：更新與健康總覽：過期、失敗、舊缺期永不顯示正常；每日期未確認標示
產品檔：src/lotto_studio/ui/health_view.py, src/lotto_studio/ui/local_data.py, src/lotto_studio/ui/texts.py, src/lotto_studio/data/due.py, src/lotto_studio/data/runs.py, src/lotto_studio/data/daily.py
替代方式（擬，未執行）：擁有者私人電腦以真實資料開啟各頁人工核對（含缺期、過期、衝突的實際狀態）；不需資料的部分用靜態檢查
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- RunStateTest.test_last_attempt_and_last_success
- RunStateTest.test_a_damaged_log_or_hand_entry_is_never_taken_for_success
- RunStateTest.test_strict_reading_of_a_bundle_record
- RunStateTest.test_every_logged_status_has_a_text
- DueTest.test_next_update
### 未驗：未執行；發布阻擋
- DueTest.test_a_missing_run_is_told_from_a_run_in_progress
- LocalOverviewTest.test_latest_draws_counts_and_times
- LocalOverviewTest.test_each_failure_is_named_and_the_last_good_draw_stays
- LocalOverviewTest.test_not_published_yet_becomes_overdue_and_is_never_normal
- LocalOverviewTest.test_an_old_gap_is_never_normal
- LocalOverviewTest.test_a_daily_draw_is_shown_as_unconfirmed
- LocalOverviewTest.test_a_contradicted_daily_draw_is_named_and_not_used
- LocalOverviewTest.test_one_unreadable_game_is_not_normal
- LocalOverviewTest.test_status_prints_the_hash_the_page_shows
- RemoteOverviewTest.test_a_failed_update_still_reaches_the_app
- RemoteOverviewTest.test_the_app_shows_daily_draws_as_the_local_page_does
- RemoteOverviewTest.test_a_daily_file_left_out_is_named_and_the_rest_stays
- RemoteOverviewTest.test_nothing_arrived_is_not_blamed_on_one_side
- RemoteOverviewTest.test_the_last_good_data_stay_while_the_service_is_down
