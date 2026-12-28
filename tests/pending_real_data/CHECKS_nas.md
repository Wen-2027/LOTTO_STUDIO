# 待驗檢查清單（nas）

說明與規則見 [README](README.md)，分組與所需真實資料見 [GROUPS](GROUPS.md)。本檔列出的「未驗」全部未通過，不得寫成已驗證。

## frozen_test_nas_check_store.py
防護：私人庫設定檢查：每一種缺失都指名、不把無法讀取當通過、不傳開獎資料
產品檔：deploy/nas/owner_pc.py
替代方式（擬，未執行）：擁有者私人電腦以實際簽發的唯讀與寫入權杖對實際私人庫執行；缺失分支以靜態核證
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- CheckStoreTest.test_needs_no_installed_packages
### 未驗（部分）：tests/unit 同名檢查只涵蓋一部分；箭頭後是涵蓋範圍，沒寫到的都未驗；發布阻擋
- CheckStoreTest.test_all_good → 只靜態：唯一送出的是固定文字；權杖不隨轉址。沒有任何一項檢查被證明會通過
- CheckStoreTest.test_what_cannot_be_read_does_not_pass → 只有「完全連不上」（本機關閉埠當代理，不帶權杖）；其他狀態碼與轉址未驗
- CheckStoreTest.test_what_the_owner_types → 不合法庫名與什麼都沒貼（真實程式）；格式不符的權杖、金鑰、兩把相同未驗
- CheckStoreTest.test_fetching_the_bundle_with_the_read_token → 連不上時不寫檔（真實）；不覆寫、有未通過不取回只靜態
### 未驗：未執行；發布阻擋
- CheckStoreTest.test_each_fault_is_named
- CheckStoreTest.test_the_life_of_a_token_is_told_but_never_counted_as_a_pass

## frozen_test_nas_install.py
防護：NAS 安裝、升級、回退、演練、發布開關、只動自己的容器、回報不含秘密
產品檔：deploy/nas/install.py, deploy/nas/nas_run.py, deploy/nas/owner_pc.py, deploy/nas/owner_report.py, deploy/nas/compose.yml
替代方式（擬，未執行）：NAS 以真實資料執行安裝、演練與一鍵流程，核對回報只含彙總；回退分支以靜態檢查
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- CommandTest.test_syntax_of_dsm_python
### 已有替代（可執行）：由指名的 tests/unit 檢查等效取代（T-88，待 L-A07 核證）
- CommandTest.test_unknown_command → `test_nas_install.py::CommandTest.test_unknown_command`
- CommandTest.test_only_files_the_digest_covers_are_deployed → `test_nas_install.py::CommandTest.test_only_files_the_digest_covers_are_deployed`
- CommandTest.test_real_run_reports_failure_and_hides_our_variables → `test_nas_install.py::CommandTest.test_real_run_reports_failure_and_hides_our_variables`
- CommandTest.test_compose_finds_docker_whatever_path_sudo_gives → `test_nas_install.py::CommandTest.test_compose_finds_docker_whatever_path_sudo_gives`
- LinkTest.test_a_dangling_link_is_no_obstacle → `test_nas_install.py::LinkTest.test_a_dangling_link_is_no_obstacle`
- LinkTest.test_nothing_outside_the_folder_is_changed → `test_nas_install.py::LinkTest.test_nothing_outside_the_folder_is_changed`

註：LinkTest 兩項只在以 root 執行，或帳號的群組編號等於使用者編號時執行；其他帳號會略過，略過時不算已驗。
### 未驗（部分）：tests/unit 同名檢查只涵蓋一部分；箭頭後是涵蓋範圍，沒寫到的都未驗；發布阻擋
- GuardTest.test_window_in_taipei_time → 當日 1440 分鐘全列舉（時刻建構方式待 L-A07，見 README「拿不準、保留執行」）
- GuardTest.test_hours_the_one_key_run_keeps_off → 同上
- GuardTest.test_every_compose_command_is_guarded → 只靜態
- CommandTest.test_files_in_the_folder_do_not_stand_in_for_modules → 兩個真實檔案以 -I 互相載入＋靜態；不放置冒名檔
- CheckTest.test_changes_nothing_and_starts_nothing → 靜態（不寫入、docker 只查詢）＋真實設定值涵蓋 compose 必填變數
- CheckTest.test_refusals → 只有本機（非 NAS）在任何指令前被拒一種；架構、空間、記憶體、帳號編號、缺 docker 未驗
- CheckTest.test_name_used_by_someone_else → 只靜態
- CheckTest.test_changed_code_or_snapshot_list → 真實交付（只含表頭）後改一段位元組，直接呼叫 handover／snapshot_source；check() 只靜態確認有呼叫兩者
- InstallTest.test_first_installation → 只靜態：步驟順序、docker／compose 子指令、無刪除類字樣
- InstallTest.test_repeating_keeps_data_and_packages → 已有資料不還原（真實）；無其他刪除、套件只裝一次只靜態
- InstallTest.test_leftovers_of_an_interrupted_run_are_removed → 只靜態
- InstallTest.test_rollback_of_the_first_version_only_stops_the_updater → 未安裝被拒；無前版時只要求 stop、檔案不變（compose 缺席，未真的停止）
- InstallTest.test_a_failed_step_stops_and_can_be_repeated → 只有第一步（前置）失敗一種；重跑未驗
- InstallTest.test_rollback_after_an_unfinished_installation → 只有各步驟失敗時的提示文字；rollback 本身未驗
- InstallTest.test_every_answer_of_due_is_accepted → 靜態：due 的回傳碼都在 verify() 接受清單；參數經 cli→python→run 傳遞未驗
- InstallTest.test_problems_after_the_start_are_reported → 只靜態
- InstallTest.test_harm_to_another_container_is_a_failure → 只靜態：消失或中斷才失敗、本專案不計；數法未驗
- InstallTest.test_others_that_cannot_be_read_stop_before_any_change → docker 缺席時停止（真實）；順序只靜態
- PublishingTest.test_publishing_on_and_off → 未安裝被拒；publish-off 清掉設定並在重啟失敗時要求刪權杖（compose 缺席；保留時段內只驗訊息）；啟用未驗
- PublishingTest.test_a_mistyped_publish_setting_changes_nothing → 無終端機即拒（真實）；設定格式的字元集合與真實金鑰長度（靜態／精確）
- PublishingTest.test_secrets_are_not_kept_where_others_can_read_them → 只靜態
- PublishingTest.test_every_account_but_root_is_known → 只以本機真實帳號核對
- PublishingTest.test_reading_is_really_tried → 只在以 root 執行時（CI 會略過）以本機真實帳號實測；ACL 未驗
- AutoTest.test_the_command_of_the_task → 只核對指令與 README 一致；不模擬 DSM 輸出
- AutoTest.test_other_answers_of_dsm → 只有沒有 DSM 程式時的 no_answer
- AutoTest.test_the_command_of_the_task_is_run_again → 只有指令跑不起來記 fail
- AutoTest.test_nothing_starts_in_the_reserved_hours → 只靜態
- AutoTest.test_a_failed_check_changes_nothing → 只有未安裝（或保留時段）一種（真實）
- AutoTest.test_goes_back_by_itself → 只靜態
- AutoTest.test_failed_rollback_stops_the_updater_and_says_so → 只靜態
- AutoTest.test_failed_sending_or_collecting_keeps_the_new_version → 只靜態
- AutoTest.test_publishing_stays_off → 產品寫出的設定下 send_again 不傳送；整個 auto 未跑
- AutoTest.test_a_damaged_daily_file_is_named_with_the_way_out → 真實 verify 訊息（表頭缺欄）符合 verify() 的比對式；回復流程未驗
- AutoTest.test_the_site_and_status_of_a_failure → 只有一筆真實紀錄（鎖定被拒，無主機與狀態碼）；主機白名單一致
- AutoTest.test_a_lost_connection_does_not_end_it → 真實斷管下 Deaf 不中斷；整個 auto 未跑
### 未驗：未執行；發布阻擋
- InstallTest.test_upgrade_and_rollback
- InstallTest.test_other_projects_may_go_on_working
- InstallTest.test_no_other_container
- AutoTest.test_everything_and_then_nothing_left_to_do
- AutoTest.test_labels_that_begin_with_task
- AutoTest.test_an_answer_nobody_expected_is_a_failure_too
- AutoTest.test_failed_drill_ends_on_the_old_version
- AutoTest.test_harm_to_another_container_goes_back_too
- AutoTest.test_the_drill_is_compared_as_a_whole
- AutoTest.test_an_interrupted_upgrade_is_repaired

## frozen_test_nas_one_key.py
防護：一鍵流程、比對、回報長度與白名單欄位、不外洩秘密
產品檔：deploy/nas/install.py, deploy/nas/nas_run.py, deploy/nas/owner_pc.py, deploy/nas/owner_report.py, deploy/nas/compose.yml, src/lotto_studio/data/bundle.py, src/lotto_studio/data/daily.py
替代方式（擬，未執行）：NAS 以真實資料執行安裝、演練與一鍵流程，核對回報只含彙總；回退分支以靜態檢查
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- ReportTest.test_every_problem_of_the_daily_page_has_a_name
### 未驗（部分）：tests/unit 同名檢查只涵蓋一部分；箭頭後是涵蓋範圍，沒寫到的都未驗；發布阻擋
- ReportTest.test_values_are_written_anew → 真實時間小寫寫法改回原式；其他寫法未驗
- ReportTest.test_the_longest_report_fits_into_the_address → 只有過長時改走剪貼簿；完整報告長度未量
- ReportTest.test_why_the_task_of_dsm_was_not_read → 只有本機真實 no_answer／fail 與 NO_TASK 兩字
- ReportTest.test_nothing_planted_comes_out → 每個欄位放入真實本機路徑、欄位格式邊界；「完整報告中單一壞值」未驗
- RunTest.test_reserved_hours_start_nothing → 真實時鐘落在時段內才實跑，其餘只靜態
- RunTest.test_each_failure_before_the_nas_stops_there → 只有摘要不符、未輸入兩種（時段內不實跑）
- RunTest.test_first_use_asks_for_the_address_once → 只有公開程式庫被拒且不儲存（時段內不實跑）
- RunTest.test_everything_goes_well → 只有 sudo 之前的傳送指令（本機 sh 實跑）
- RunTest.test_not_let_in_or_damaged_on_the_way → 只有內容改一位元組不換版；登入被拒未驗
### 未驗：未執行；發布阻擋
- ReportTest.test_the_clock_of_the_run
- RunTest.test_pasting_again_skips_what_is_done
- RunTest.test_wrong_sudo_password_or_lost_connection
- RunTest.test_failures_on_the_nas_end_it
- RunTest.test_failures_after_the_nas
- RunTest.test_publishing_off_and_switched_on

## frozen_test_nas_owner_pc.py
防護：擁有者電腦取回快照、加密備份與還原、重試、不覆寫
產品檔：deploy/nas/install.py, deploy/nas/nas_run.py, deploy/nas/owner_pc.py, deploy/nas/owner_report.py, deploy/nas/compose.yml, src/lotto_studio/data/snapshot.py, src/lotto_studio/data/store.py
替代方式（擬，未執行）：NAS 以真實資料執行安裝、演練與一鍵流程，核對回報只含彙總；回退分支以靜態檢查
### 已有替代（可執行）：同一檢查原樣仍在 tests/unit
- OwnerPcTest.test_needs_no_installed_packages
### 已有替代（可執行）：由指名的 tests/unit 檢查等效取代（T-88，待 L-A07 核證）
- OwnerPcTest.test_refusals_hand_over_nothing → `test_nas_owner_pc.py::OwnerPcTest.test_refusals_hand_over_nothing`
- BackupTest.test_unsafe_arguments → `test_nas_owner_pc.py::BackupTest.test_unsafe_arguments`
### 未驗（部分）：tests/unit 同名檢查只涵蓋一部分；箭頭後是涵蓋範圍，沒寫到的都未驗；發布阻擋
- OwnerPcTest.test_hand_over → 以只含表頭的資料實跑；含資料列的快照未驗
- BackupTest.test_complete_and_repeatable → 本機 sh 跑送出指令、產品的複製與還原演練（只含表頭）；不經 ssh
- BackupTest.test_a_failure_leaves_nothing_in_the_way → 只有連不上（本機關閉埠）；傳輸中斷、內容損壞未驗
- BackupTest.test_a_kept_backup_is_never_lost → damage() 認得改動（真實）；移開不刪只靜態
- BackupTest.test_a_backup_in_use_is_not_taken_for_damaged → 只有清單讀不到（該處是資料夾）；Windows 檔案占用未驗
- BackupTest.test_other_content_under_the_same_name_does_not_replace_it → 只靜態
- BackupTest.test_key_can_only_send → 真實產生的金鑰、登記指令與強制指令在本機 sh 實跑；sshd 與 restrict 未驗
- BackupTest.test_key_refused_by_the_nas → 只有連不上；NAS 不接受金鑰、沒有家目錄未驗
