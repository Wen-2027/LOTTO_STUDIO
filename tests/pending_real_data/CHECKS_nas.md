# 待驗檢查清單（nas）

說明與規則見 [README](README.md)，分組與所需真實資料見 [GROUPS](GROUPS.md)。本檔列出的「未驗」全部未通過，不得寫成已驗證。

## frozen_test_nas_check_store.py
防護：私人庫設定檢查：每一種缺失都指名、不把無法讀取當通過、不傳開獎資料
產品檔：deploy/nas/owner_pc.py
替代方式（擬，未執行）：擁有者私人電腦以實際簽發的唯讀與寫入權杖對實際私人庫執行；缺失分支以靜態核證
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- CheckStoreTest.test_needs_no_installed_packages
### 未驗：未執行；發布阻擋
- CheckStoreTest.test_all_good
- CheckStoreTest.test_each_fault_is_named
- CheckStoreTest.test_the_life_of_a_token_is_told_but_never_counted_as_a_pass
- CheckStoreTest.test_what_cannot_be_read_does_not_pass
- CheckStoreTest.test_what_the_owner_types
- CheckStoreTest.test_fetching_the_bundle_with_the_read_token

## frozen_test_nas_install.py
防護：NAS 安裝、升級、回退、演練、發布開關、只動自己的容器、回報不含秘密
產品檔：deploy/nas/install.py, deploy/nas/nas_run.py, deploy/nas/owner_pc.py, deploy/nas/owner_report.py, deploy/nas/compose.yml
替代方式（擬，未執行）：NAS 以真實資料執行安裝、演練與一鍵流程，核對回報只含彙總；回退分支以靜態檢查
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- CommandTest.test_syntax_of_dsm_python
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- GuardTest.test_window_in_taipei_time
- GuardTest.test_hours_the_one_key_run_keeps_off
- CommandTest.test_files_in_the_folder_do_not_stand_in_for_modules
- CommandTest.test_unknown_command
- AutoTest.test_the_command_of_the_task
### 未驗：未執行；發布阻擋
- CheckTest.test_changes_nothing_and_starts_nothing
- CheckTest.test_refusals
- CheckTest.test_name_used_by_someone_else
- CheckTest.test_changed_code_or_snapshot_list
- GuardTest.test_every_compose_command_is_guarded
- InstallTest.test_first_installation
- InstallTest.test_repeating_keeps_data_and_packages
- InstallTest.test_leftovers_of_an_interrupted_run_are_removed
- InstallTest.test_upgrade_and_rollback
- InstallTest.test_rollback_of_the_first_version_only_stops_the_updater
- InstallTest.test_a_failed_step_stops_and_can_be_repeated
- InstallTest.test_rollback_after_an_unfinished_installation
- InstallTest.test_every_answer_of_due_is_accepted
- InstallTest.test_problems_after_the_start_are_reported
- InstallTest.test_other_projects_may_go_on_working
- InstallTest.test_no_other_container
- InstallTest.test_harm_to_another_container_is_a_failure
- InstallTest.test_others_that_cannot_be_read_stop_before_any_change
- LinkTest.test_a_dangling_link_is_no_obstacle
- LinkTest.test_nothing_outside_the_folder_is_changed
- CommandTest.test_only_files_the_digest_covers_are_deployed
- CommandTest.test_real_run_reports_failure_and_hides_our_variables
- CommandTest.test_compose_finds_docker_whatever_path_sudo_gives
- PublishingTest.test_publishing_on_and_off
- PublishingTest.test_a_mistyped_publish_setting_changes_nothing
- PublishingTest.test_secrets_are_not_kept_where_others_can_read_them
- PublishingTest.test_every_account_but_root_is_known
- PublishingTest.test_reading_is_really_tried
- AutoTest.test_everything_and_then_nothing_left_to_do
- AutoTest.test_the_site_and_status_of_a_failure
- AutoTest.test_a_damaged_daily_file_is_named_with_the_way_out
- AutoTest.test_publishing_stays_off
- AutoTest.test_labels_that_begin_with_task
- AutoTest.test_other_answers_of_dsm
- AutoTest.test_the_command_of_the_task_is_run_again
- AutoTest.test_nothing_starts_in_the_reserved_hours
- AutoTest.test_a_failed_check_changes_nothing
- AutoTest.test_goes_back_by_itself
- AutoTest.test_an_answer_nobody_expected_is_a_failure_too
- AutoTest.test_failed_drill_ends_on_the_old_version
- AutoTest.test_harm_to_another_container_goes_back_too
- AutoTest.test_the_drill_is_compared_as_a_whole
- AutoTest.test_failed_rollback_stops_the_updater_and_says_so
- AutoTest.test_an_interrupted_upgrade_is_repaired
- AutoTest.test_failed_sending_or_collecting_keeps_the_new_version
- AutoTest.test_a_lost_connection_does_not_end_it

## frozen_test_nas_one_key.py
防護：一鍵流程、比對、回報長度與白名單欄位、不外洩秘密
產品檔：deploy/nas/install.py, deploy/nas/nas_run.py, deploy/nas/owner_pc.py, deploy/nas/owner_report.py, deploy/nas/compose.yml, src/lotto_studio/data/bundle.py, src/lotto_studio/data/daily.py
替代方式（擬，未執行）：NAS 以真實資料執行安裝、演練與一鍵流程，核對回報只含彙總；回退分支以靜態檢查
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- ReportTest.test_every_problem_of_the_daily_page_has_a_name
- ReportTest.test_values_are_written_anew
### 未驗：未執行；發布阻擋
- RunTest.test_everything_goes_well
- RunTest.test_pasting_again_skips_what_is_done
- RunTest.test_reserved_hours_start_nothing
- RunTest.test_each_failure_before_the_nas_stops_there
- RunTest.test_not_let_in_or_damaged_on_the_way
- RunTest.test_wrong_sudo_password_or_lost_connection
- RunTest.test_failures_on_the_nas_end_it
- RunTest.test_failures_after_the_nas
- RunTest.test_publishing_off_and_switched_on
- RunTest.test_first_use_asks_for_the_address_once
- ReportTest.test_the_longest_report_fits_into_the_address
- ReportTest.test_why_the_task_of_dsm_was_not_read
- ReportTest.test_nothing_planted_comes_out
- ReportTest.test_the_clock_of_the_run

## frozen_test_nas_owner_pc.py
防護：擁有者電腦取回快照、加密備份與還原、重試、不覆寫
產品檔：deploy/nas/install.py, deploy/nas/nas_run.py, deploy/nas/owner_pc.py, deploy/nas/owner_report.py, deploy/nas/compose.yml, src/lotto_studio/data/snapshot.py, src/lotto_studio/data/store.py
替代方式（擬，未執行）：NAS 以真實資料執行安裝、演練與一鍵流程，核對回報只含彙總；回退分支以靜態檢查
### 未驗（部分）：tests/unit 同名檢查仍執行，但輸入或替身已改，是否等效未經核證；發布阻擋
- OwnerPcTest.test_needs_no_installed_packages
### 未驗：未執行；發布阻擋
- OwnerPcTest.test_hand_over
- OwnerPcTest.test_refusals_hand_over_nothing
- BackupTest.test_complete_and_repeatable
- BackupTest.test_a_failure_leaves_nothing_in_the_way
- BackupTest.test_a_kept_backup_is_never_lost
- BackupTest.test_a_backup_in_use_is_not_taken_for_damaged
- BackupTest.test_other_content_under_the_same_name_does_not_replace_it
- BackupTest.test_key_can_only_send
- BackupTest.test_key_refused_by_the_nas
- BackupTest.test_unsafe_arguments
