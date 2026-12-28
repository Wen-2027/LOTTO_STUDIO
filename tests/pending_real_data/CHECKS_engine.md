# 待驗檢查清單（engine）

說明與規則見 [README](README.md)，分組與所需真實資料見 [GROUPS](GROUPS.md)。本檔列出的「未驗」全部未通過，不得寫成已驗證。

## frozen_test_backtest_walk.py
防護：回測不偷看未來、逐期對獎與級距表分期、缺特別號、隨機對照與檢定、不合法輸入拒絕
產品檔：src/lotto_studio/backtest/__init__.py, src/lotto_studio/backtest/walk.py, src/lotto_studio/backtest/baseline.py, src/lotto_studio/domain/prizes.py, src/lotto_studio/domain/models.py, src/lotto_studio/engine/api.py
替代方式（擬，未執行）：擁有者端以真實資料跑 scripts/owner_acceptance.py recheck（leakage_and_repeat、random_control）；walk.py 結構靜態檢查（已加，只看程式結構）；檢定與機率用精確組合
T-59（回測基準改精確計算）後：原檔匯入的 `simulate` 已移除，整個原檔須改寫介面呼叫才能再執行；`tests/unit/test_backtest_walk.py` 不受影響。
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- ChanceTest.test_probabilities_match_the_combination_counts
- ChanceTest.test_binomial_p_value
### 未驗：未執行；發布阻擋
- LeakageTest.test_strategy_sees_only_earlier_draws
- LeakageTest.test_removing_later_draws_changes_nothing_earlier
- LeakageTest.test_the_judged_draw_does_not_change_its_own_tickets
- ReproducibilityTest.test_same_inputs_same_results
- ReproducibilityTest.test_bitmaps_kept_between_periods_change_no_ticket
- ReproducibilityTest.test_report_lists_the_time_limited_periods_of_that_run_only
- ReproducibilityTest.test_the_engine_refinement_cap_lists_the_period
- ReproducibilityTest.test_settings_that_would_leak_or_drift_are_refused
- GradingTest.test_hits_extra_and_tiers
- GradingTest.test_unverified_rules_give_hit_counts_only
- GradingTest.test_each_period_uses_its_own_table_and_every_tier_is_counted_as_a_test
- GradingTest.test_a_missing_extra_is_left_out
- GradingTest.test_illegal_input_is_refused
- ChanceTest.test_random_strategy_falls_inside_the_simulated_range
- ChanceTest.test_one_ticket_uses_the_binomial_test_and_more_tests_lower_the_level
- ChanceTest.test_tickets_without_h4
- ChanceTest.test_repeated_second_numbers_need_h6_off

## frozen_g8_test_backtest_walk.py
防護：第一輪新增的檢查（原版保存）：回測不偷看未來、逐期對獎與級距表分期、缺特別號、隨機對照與檢定、不合法輸入拒絕
產品檔：src/lotto_studio/backtest/__init__.py, src/lotto_studio/backtest/walk.py, src/lotto_studio/backtest/baseline.py, src/lotto_studio/domain/prizes.py, src/lotto_studio/domain/models.py, src/lotto_studio/engine/api.py
替代方式（擬，未執行）：擁有者端以真實資料跑 scripts/owner_acceptance.py recheck（leakage_and_repeat、random_control）；walk.py 結構靜態檢查（已加，只看程式結構）；檢定與機率用精確組合
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- ChanceTest.test_union_hit_moments_are_hypergeometric
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- StrategyWithoutDataTest.test_random_control_is_legal_and_reproducible
- StrategyWithoutDataTest.test_engine_strategy_repeats_and_lists_the_refinement_cap
- StrategyWithoutDataTest.test_settings_that_would_leak_or_drift_are_refused
- StrategyWithoutDataTest.test_without_data_nothing_is_judged

## frozen_test_engine_concurrency.py
防護：併行產號彼此隔離且仍符合條件
產品檔：src/lotto_studio/engine/__init__.py, src/lotto_studio/engine/api.py, src/lotto_studio/engine/combos.py, src/lotto_studio/engine/context.py, src/lotto_studio/engine/filters.py, src/lotto_studio/engine/proofs.py, src/lotto_studio/engine/relax.py, src/lotto_studio/engine/sampler.py, src/lotto_studio/engine/verify.py, src/lotto_studio/domain/__init__.py, src/lotto_studio/domain/conditions.py, src/lotto_studio/domain/games.py, src/lotto_studio/domain/models.py
替代方式（擬，未執行）：擁有者私人電腦或 NAS 以真實歷史區段跑同一性質（verify_ticket、零重疊、放寬與鎖定紀錄）；不需歷史的部分用精確組合比對
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- ConcurrencyTest.test_parallel_requests_break_no_constraint
- CheckerTest.test_a_broken_answer_is_reported

## frozen_test_engine_contract.py
防護：輸入驗證、history_hash、歷史不足時的條件降級、上期號碼來源
產品檔：src/lotto_studio/engine/__init__.py, src/lotto_studio/engine/api.py, src/lotto_studio/engine/combos.py, src/lotto_studio/engine/context.py, src/lotto_studio/engine/filters.py, src/lotto_studio/engine/proofs.py, src/lotto_studio/engine/relax.py, src/lotto_studio/engine/sampler.py, src/lotto_studio/engine/verify.py, src/lotto_studio/domain/__init__.py, src/lotto_studio/domain/conditions.py, src/lotto_studio/domain/games.py, src/lotto_studio/domain/models.py
替代方式（擬，未執行）：擁有者私人電腦或 NAS 以真實歷史區段跑同一性質（verify_ticket、零重疊、放寬與鎖定紀錄）；不需歷史的部分用精確組合比對
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- InvalidRequestTest.test_defaults
- InvalidRequestTest.test_omitted_entry_keys_and_lists
- DataTest.test_default_request_without_data_suspends_and_says_so
- DataTest.test_locked_condition_without_data_stops
- DataTest.test_disabled_condition_is_not_reported
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- InvalidRequestTest.test_rejected_payloads
- DataTest.test_response_is_json_and_seed_returned
### 未驗：未執行；發布阻擋
- InvalidRequestTest.test_numeric_periods_compare_as_numbers
- DataTest.test_history_hash_format
- DataTest.test_each_history_condition_shortage
- DataTest.test_previous_source

## frozen_test_engine_counts.py
防護：通過組合數精確、歷史條件計數
產品檔：src/lotto_studio/engine/__init__.py, src/lotto_studio/engine/api.py, src/lotto_studio/engine/combos.py, src/lotto_studio/engine/context.py, src/lotto_studio/engine/filters.py, src/lotto_studio/engine/proofs.py, src/lotto_studio/engine/relax.py, src/lotto_studio/engine/sampler.py, src/lotto_studio/engine/verify.py, src/lotto_studio/domain/__init__.py, src/lotto_studio/domain/conditions.py, src/lotto_studio/domain/games.py, src/lotto_studio/domain/models.py
替代方式（擬，未執行）：擁有者私人電腦或 NAS 以真實歷史區段跑同一性質（verify_ticket、零重疊、放寬與鎖定紀錄）；不需歷史的部分用精確組合比對
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- CountTest.test_defaults_without_data_and_generate_agree
- CountTest.test_single_condition_exact_count
- CountTest.test_nothing_enabled_and_empty_joint
- CountTest.test_s01_is_ignored_and_m_too
- CountTest.test_counting_is_not_blocked_by_generation
- CountTest.test_counting_keeps_no_candidates
- CountTest.test_to_dict_and_exports
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- CountTest.test_invalid_and_limits
- CountTest.test_generate_is_not_busy_while_counting
### 未驗：未執行；發布阻擋
- CountTest.test_history_condition

## frozen_test_engine_golden.py
防護：固定種子的輸出一致（快取與最佳化不改結果）
產品檔：src/lotto_studio/engine/__init__.py, src/lotto_studio/engine/api.py, src/lotto_studio/engine/combos.py, src/lotto_studio/engine/context.py, src/lotto_studio/engine/filters.py, src/lotto_studio/engine/proofs.py, src/lotto_studio/engine/relax.py, src/lotto_studio/engine/sampler.py, src/lotto_studio/engine/verify.py, src/lotto_studio/domain/__init__.py, src/lotto_studio/domain/conditions.py, src/lotto_studio/domain/games.py, src/lotto_studio/domain/models.py
替代方式（擬，未執行）：擁有者私人電腦或 NAS 以真實歷史區段跑同一性質（verify_ticket、零重疊、放寬與鎖定紀錄）；不需歷史的部分用精確組合比對
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- GoldenTest.test_outputs_are_bit_identical

## frozen_test_engine_memory.py
防護：配置器設定與失敗時不影響請求、每次請求後釋放記憶體
產品檔：src/lotto_studio/__init__.py, src/lotto_studio/engine/api.py
替代方式（擬，未執行）：靜態核證失敗分支；正式環境的 glibc 上實際執行並記錄記憶體
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- AllocatorTest.test_arenas_are_limited_on_glibc
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- AllocatorTest.test_each_request_releases_free_memory
### 未驗：未執行；發布阻擋
- AllocatorTest.test_other_libcs_and_failed_calls_are_silent

## frozen_test_engine_prizes.py
防護：獎級規則表與分期、組合數
產品檔：src/lotto_studio/domain/prizes.py
替代方式（擬，未執行）：精確組合（多數檢查原樣在 tests/unit）
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- GradingTest.test_empty_input
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- PeriodBoundaryTest.test_each_period_picks_its_own_table
- PeriodBoundaryTest.test_rule_changes
- PeriodBoundaryTest.test_tables_are_in_order_and_carry_their_evidence
- PeriodBoundaryTest.test_rules_from_113_row_by_row
- GradingTest.test_eight_and_ten_tier_tables_give_the_spec_combination_counts
- GradingTest.test_batch_over_periods_and_tickets
### 未驗：未執行；發布阻擋
- PeriodBoundaryTest.test_unknown_periods_are_not_verified_and_borrow_nothing
- GradingTest.test_bad_input_is_rejected

## frozen_test_engine_properties.py
防護：14 項硬性條件與獨立驗證器一致、加權、熱冷號
產品檔：src/lotto_studio/engine/__init__.py, src/lotto_studio/engine/api.py, src/lotto_studio/engine/combos.py, src/lotto_studio/engine/context.py, src/lotto_studio/engine/filters.py, src/lotto_studio/engine/proofs.py, src/lotto_studio/engine/relax.py, src/lotto_studio/engine/sampler.py, src/lotto_studio/engine/verify.py, src/lotto_studio/domain/__init__.py, src/lotto_studio/domain/conditions.py, src/lotto_studio/domain/games.py, src/lotto_studio/domain/models.py
替代方式（擬，未執行）：擁有者私人電腦或 NAS 以真實歷史區段跑同一性質（verify_ticket、零重疊、放寬與鎖定紀錄）；不需歷史的部分用精確組合比對
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- EnumerationTest.test_small_pool_matches_itertools
- EnumerationTest.test_p_space_is_complete_and_ordered
- EnumerationTest.test_block_masks_match_block_numbers
- InvariantTest.test_identical_tickets_never_appear
- ReproducibilityTest.test_relaxed_result_equals_direct_run_of_applied_conditions
### 已有替代（可執行）：由指名的替代檢查涵蓋（T-92，待 L-A07 核證）
- CacheTest.test_only_the_changed_condition_is_evaluated_again → `test_engine_properties.py::CacheTest.test_only_the_changed_condition_is_evaluated_again`
- WeightTest.test_sampling_is_proportional_to_weight → `test_engine_properties.py::WeightTest.test_sampling_is_proportional_to_weight`
- SizeAndHotColdTest.test_big_numbers_start_above_24_and_19 → `test_engine_properties.py::SizeTest.test_big_numbers_start_above_24_and_19`
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- InvariantTest.test_full_disjoint_sets_over_seeds
- InvariantTest.test_without_disjoint_constraints
- InvariantTest.test_h6_off_keeps_h4
- ReproducibilityTest.test_same_input_same_output
### 未驗：未執行；發布阻擋
- PredicateAgreementTest.test_random_parameters
- WeightTest.test_categories_do_not_overlap
- WeightTest.test_row_weight_is_the_product_over_both_categories
- WeightTest.test_defaults_leave_previous_numbers_unweighted
- SizeAndHotColdTest.test_hot_and_cold_never_overlap_and_full_history_is_used
- InvariantTest.test_all_fourteen_conditions_with_abstract_history

T-92 仍缺（新檢查 `test_engine_user_rules.py` 只涵蓋不需歷史的部分，下列各項列類不因它改變）：

| 原檢查 | 可執行部分 | 仍缺 |
|---|---|---|
| 隨機參數的覆核器一致 | S02～S05、S08～S12 固定合法參數的整空間比對與精確切片 | 隨機參數、S01／S06／S07／S13／S14 |
| S01 加權另三項、熱冷號 | 無 | 上期號碼、歷史 |
| 14 條全開、跨組與種子不變量、同輸入同輸出 | 9 條件的硬性規則、零重疊、種子 | S01／S06／S07／S13／S14 有資料時 |

## frozen_test_engine_shared_bitmaps.py
防護：跨期重用位圖不改結果、歷史改變時不誤用
產品檔：src/lotto_studio/engine/__init__.py, src/lotto_studio/engine/api.py, src/lotto_studio/engine/combos.py, src/lotto_studio/engine/context.py, src/lotto_studio/engine/filters.py, src/lotto_studio/engine/proofs.py, src/lotto_studio/engine/relax.py, src/lotto_studio/engine/sampler.py, src/lotto_studio/engine/verify.py, src/lotto_studio/domain/__init__.py, src/lotto_studio/domain/conditions.py, src/lotto_studio/domain/games.py, src/lotto_studio/domain/models.py
替代方式（擬，未執行）：擁有者私人電腦或 NAS 以真實歷史區段跑同一性質（verify_ticket、零重疊、放寬與鎖定紀錄）；不需歷史的部分用精確組合比對
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- SameResponseTest.test_cold_and_warm_cache_give_the_uncached_response
- SharedCacheTest.test_shared_filters_cannot_read_history
- SharedCacheTest.test_a_shared_filter_is_evaluated_once_per_value_and_pool
- ProcessCacheTest.test_a_later_request_reuses_history_free_filters_and_answers_the_same
### 未驗：未執行；發布阻擋
- SharedCacheTest.test_the_cache_is_bounded_and_a_stopped_build_adds_nothing
- ProcessCacheTest.test_least_recently_used_entries_leave_first
- ProcessCacheTest.test_there_is_always_room_for_a_new_entry

## frozen_test_engine_solving.py
防護：跨組零重疊、放寬順序與鎖定、搜尋預算、不可行證明
產品檔：src/lotto_studio/engine/__init__.py, src/lotto_studio/engine/api.py, src/lotto_studio/engine/combos.py, src/lotto_studio/engine/context.py, src/lotto_studio/engine/filters.py, src/lotto_studio/engine/proofs.py, src/lotto_studio/engine/relax.py, src/lotto_studio/engine/sampler.py, src/lotto_studio/engine/verify.py, src/lotto_studio/domain/__init__.py, src/lotto_studio/domain/conditions.py, src/lotto_studio/domain/games.py, src/lotto_studio/domain/models.py
替代方式（擬，未執行）：擁有者私人電腦或 NAS 以真實歷史區段跑同一性質（verify_ticket、零重疊、放寬與鎖定紀錄）；不需歷史的部分用精確組合比對
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- ProofTest.test_proof_1_empty_set
- ProofTest.test_proof_2_capacity_gives_capacity_tickets_and_never_relaxes
- ProofTest.test_proof_2_with_nothing_to_give
- ProofTest.test_proof_2_with_fewer_than_capacity
- ProofTest.test_proof_3_counting
- ProofTest.test_proof_4_sum
- ProofTest.test_proof_5_exhaustive_search
- RelaxTest.test_default_sequence_order
- RelaxTest.test_order_accumulation_and_truncation
- RelaxTest.test_big_set_grows_to_neighbouring_counts
- RelaxTest.test_hot_cold_ranges_widen_together
- RelaxTest.test_locked_disabled_and_s01_never_move
- RelaxTest.test_relaxes_until_feasible_and_logs
- RelaxTest.test_custom_order_takes_effect
- RelaxTest.test_locked_condition_is_never_relaxed
- RelaxTest.test_suspended_conditions_stay_out_of_the_log
- LeastRelaxedStageTest.test_useless_relaxation_is_not_returned
- LeastRelaxedStageTest.test_stops_partway_through_the_steps
- LeastRelaxedStageTest.test_limit_while_looking_for_an_earlier_stage_is_marked
- LeastRelaxedStageTest.test_no_ticket_at_all_keeps_the_whole_log
- RefineCapTest.test_hard_locked_cases_answer_in_seconds
- RefineCapTest.test_a_second_request_is_served_while_the_first_is_refining
- MemoryTest.test_fifty_tickets_without_h4_end_to_end
- MemoryTest.test_h6_holds_without_h4
- LimitTest.test_node_budget_is_shared_by_all_relaxation_steps
- LimitTest.test_limit_after_a_proof_keeps_the_proof
### 已有替代（可執行）：由指名的替代檢查涵蓋（T-92，待 L-A07 核證）
- LimitTest.test_node_limit_keeps_what_was_found_and_never_relaxes → `test_engine_solving.py::LimitTest.test_node_limit_keeps_what_was_found_and_never_relaxes`
- LimitTest.test_time_limit_never_relaxes → `test_engine_solving.py::LimitTest.test_time_limit_never_relaxes`
- LimitTest.test_timeout_during_a_search_does_not_relax → `test_engine_solving.py::LimitTest.test_timeout_during_a_search_does_not_relax`
- LimitTest.test_nothing_found_after_a_proof_is_infeasible_even_if_search_was_cut → `test_engine_solving.py::LimitTest.test_nothing_found_after_a_proof_is_infeasible_even_if_search_was_cut`
- StepAsideTest.test_other_requests_are_served_while_a_long_search_goes_on → `test_engine_solving.py::StepAsideTest.test_other_requests_are_served_while_a_long_search_goes_on`
- StepAsideTest.test_only_one_search_runs_beside_the_holder → `test_engine_solving.py::StepAsideTest.test_only_one_search_runs_beside_the_holder`
- MemoryTest.test_nth_free_matches_brute_force → `test_engine_solving.py::MemoryTest.test_nth_free_matches_brute_force`
- MemoryTest.test_without_h4_draws_distinct_rows_without_copying → `test_engine_solving.py::MemoryTest.test_without_h4_draws_distinct_rows_without_copying`
- MemoryTest.test_without_replacement_exhausts_small_set → `test_engine_solving.py::MemoryTest.test_without_replacement_exhausts_small_set`
- MemoryTest.test_h4_backtracking_does_not_copy_parent → `test_engine_solving.py::MemoryTest.test_h4_backtracking_does_not_copy_parent`
- MemoryTest.test_pruned_level_still_extends_the_best_set → `test_engine_solving.py::MemoryTest.test_pruned_level_still_extends_the_best_set`
- LockWaitTest.test_wait_counts_against_time_limit → `test_engine_solving.py::LockWaitTest.test_wait_counts_against_time_limit`
- LockWaitTest.test_busy_engine_returns_unknown → `test_engine_solving.py::LockWaitTest.test_busy_engine_returns_unknown`
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- RelaxTest.test_all_conditions_locked_out_of_reach
- VerifierTest.test_detects_violations
- VerifierTest.test_partial_bounds
- VerifierTest.test_suspensions_are_checked_independently
- VerifierTest.test_no_relaxation_allowed_over_capacity
### 未驗：未執行；發布阻擋
- LimitTest.test_a_time_limit_between_relaxation_steps_adds_no_further_step
- LimitTest.test_failed_verification_releases_nothing
- LeastRelaxedStageTest.test_undecided_stages_are_retried_with_a_larger_share
- RefineCapTest.test_the_cap_is_marked_but_is_not_a_request_timeout
- RefineCapTest.test_the_request_deadline_is_still_reported
- RefineSpeedTest.test_no_relaxation_is_checked_however_slow_the_machine
- RefineSpeedTest.test_an_undecided_stage_is_given_up_at_the_largest_share
- StepAsideTest.test_stepping_aside_changes_neither_tickets_nor_nodes
- StepAsideTest.test_a_large_candidate_set_keeps_the_lock

T-92 指名替代的差異：不再傳上期號碼（受驗性質不依賴它）；原注入例外、替身鎖與改常數者，改用正式常數、真實鎖與真實時鐘；手寫候選遮罩改為引擎對合法參數實際建出的候選列。

T-92 仍缺：

| 原檢查 | 為何仍未驗 |
|---|---|
| 覆核器四項 | 票由引擎以固定種子產生（L-A07 #150 列部分）；S14 違規與「有資料卻暫停」需上期號碼 |
| 全部鎖定仍達不到 | 原輸入含歷史，歷史條件的放寬未走到 |
| 放寬步之間逾時、覆核失敗不放行 | 須注入例外或代用回傳值 |
| 未定階段重試、細化上限兩項、細化速度兩項、讓鎖不改結果、大候選集保鎖 | 須改產品常數或注入例外，正式常數下無法穩定觸發 |

## frozen_test_stats_extra.py
防護：特別號與第二區的次數、遺漏、熱冷、鄰號率
產品檔：src/lotto_studio/stats/__init__.py, src/lotto_studio/stats/extra.py
替代方式（擬，未執行）：擁有者私人電腦以真實歷史區段，用另一支獨立程式重算後逐值比對
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- ExtraStatisticsTest.test_defaults
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- ExtraStatisticsTest.test_nothing_recorded_is_never_filled_in
### 未驗：未執行；發布阻擋
- ExtraStatisticsTest.test_window_counts_gaps_and_rates
- ExtraStatisticsTest.test_short_window_and_full_history
- ExtraStatisticsTest.test_hot_cold_need_enough_history
- ExtraStatisticsTest.test_lotto_special_number_ignores_main_numbers
- ExtraStatisticsTest.test_bad_input_is_reported_not_raised

## frozen_test_stats_main.py
防護：第一區次數、均勻性檢定與校正
產品檔：src/lotto_studio/stats/__init__.py, src/lotto_studio/stats/main.py
替代方式（擬，未執行）：擁有者私人電腦以真實歷史區段，用另一支獨立程式重算後逐值比對
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- UniformityTest.test_chi2_tail
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- MainStatisticsTest.test_bad_input_and_no_data
### 未驗：未執行；發布阻擋
- MainStatisticsTest.test_hand_made_input
- MainStatisticsTest.test_parsed_history_is_accepted
- UniformityTest.test_statistic_and_correction
- UniformityTest.test_corrected_statistic_has_the_chi_square_mean
