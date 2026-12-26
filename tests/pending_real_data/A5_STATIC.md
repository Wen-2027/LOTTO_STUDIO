# A5（權限、加密、簽章、撤權、防回放、秘密、傳輸許可）靜態核證紀錄

供 L-A07 判定是否證明等效。**本檔不判通過、不放行，清冊判定與件數不變，119 項仍列未驗。** 分級見 Issue #1 留言 8089640714（D-091）。

基準：next 31553bf（含 #160）。自開工基準 d2ee13e 起，`src`、`deploy` 只有 `ui/remote.py` 改動，該檔行號已重對。未比對 #160 新增的 `test_c1_restored.py` 是否另有涵蓋。

## 分類規則
一項原檢查有多個斷言時，取完成其 A5 斷言所需最弱的手段：②既有可執行檢查 < ③本次補測（`tests/unit/test_a5_supplement.py`） < ①靜態 < ④實機。③、①各列的說明可能含部分實跑。「同名」指可執行版與原檢查同名；其輸入只有表頭，不等於原輸入。

## 核到哪裡（依 Owner 最新定版收尾）
| 範圍 | 件數 | 做到的程度 |
|---|---|---|
| 甲：基本功能啟用相關（密文包與簽章、私人庫、接收端與撤權、秘密、本機讀取） | ①靜態 30、②既有 16、③補測 16、④實機 12（合計 74） | 已讀原檢查與產品碼、附位置。①為單人讀碼，未經第二人覆核 |
| 乙：其餘（驗收報告、NAS 安裝與電腦端工具、庫房閘門、匯出） | ①靜態 26、②既有 1、③補測 14、④實機 4（合計 45） | 只作初分與位置指引，**未逐分支寫出、未覆核**；不影響基本功能的部分後補 |

合計：①靜態 56、②既有 17、③補測 30、④實機 16（合計 119）。未做：突變驗證（補測是否抓得到被改壞的產品碼未逐項試）、快照清單竄改的實跑、瀏覽器端 `ui/remote.js` 的逐分支紀錄（只有 `test_crypto_access.AccessEndsTest.test_the_browser_side_forgets_in_order` 與 test_ui_remote_data 的靜態檢查）。

`scripts/real_data_check.py`（#154）不含任何 A5 項目（其 X1 即列未驗），④不會由它順帶完成。

## 讀碼發現（未改碼）
- D1（缺陷，已修）：開工基準的 `_secrets_present` 只看 `st.secrets` 最上層名稱；#160 已併入遞迴檢查（`ui/remote.py` 221-233）。本次未發現其他缺陷。
- L1（限制）：`current()` 306-322 不以其他工作階段抬高後的下限重查已持有的包；舊包最多續用 12 小時。下限在接受時套用。
- L2（限制）：`install.py` `accounts` 451-456 只列 /etc/passwd，網域或 LDAP 帳號不會被實際試讀。
- P1（排程問題）：④的雲端項目要先有限定 Owner 的真實資料啟用，而啟用裁定又以安全核證為前提；須由 L-A04、L-A07 定先後。

## ④ Owner 一次性操作素材（未成稿；不要求 Owner 試跑未定版工具）
- O1 私人電腦，用資料副本、不上傳：`data_cli.py publish --to <本機資料夾>` 做放行來源往返與來源紀錄比對；`owner_acceptance` 連跑兩次核對只有彙總。
- O2 NAS：真實發布後再跑一次應為 unchanged；以唯讀權杖充當寫入權杖跑一次應失敗且訊息不含秘密，隨即復原；備份金鑰那一行為 restrict＋command。
- O3 真實權杖：`owner_pc.py check-store`（15 項）與 `--save` 取回。
- O4 部署上的瀏覽器：未登入看不到資料；登入後各頁正常；登出、撤銷權杖、移除資料包後資料與結果消失；另一瀏覽器看不到；檢視畫面與平台日誌無庫名、權杖、金鑰、號碼。

## 甲：基本功能啟用相關
| 原檢查 | 類 | 依據與限制 |
|---|---|---|
| test_data_bundle BundleTest.round_trip | ②既有 | test_data_bundle.BundleTest.test_round_trip；同斷言（往返、密文不含明文、每次新 nonce），成員只有表頭 |
| test_data_bundle BundleTest.any_changed_byte_is_refused | ②既有 | test_data_bundle.BundleTest.test_any_changed_byte_is_refused；同斷言 |
| test_data_bundle BundleTest.wrong_key_and_bad_keys | ③補測 | test_data_bundle 同名＋test_a5_supplement.test_keys_of_a_wrong_length_or_form（長度 0/16/33、壞字串） |
| test_data_bundle BundleTest.every_truncation_and_extension_is_refused | ②既有 | test_data_bundle 同名；延伸位元組改用末位元組 |
| test_data_bundle BundleTest.reader_refuses_a_bundle_older_than_its_floor | ③補測 | test_data_bundle 同名＋test_a5_supplement.test_the_minimum_itself_is_accepted_and_an_unusable_one_is_not |
| test_data_bundle TemplateTest.every_implementation_refuses_raw_bytes | ②既有 | test_data_bundle.TemplateTest 同名（拒絕方向）；get 上限在 test_crypto_access.test_opaque_bytes_over_a_limit_are_refused。合法 put 的正向見 O1 |
| test_data_bundle TemplateTest.get_and_put_cannot_be_replaced | ③補測 | test_data_bundle 同名＋test_a5_supplement.test_neither_get_nor_put_can_be_replaced |
| test_data_bundle SignatureTest.the_server_opens_what_the_nas_signed | ②既有 | test_data_bundle.SignatureTest 同名 |
| test_data_bundle SignatureTest.the_signing_seed_is_derived_for_signing_alone | ②既有 | test_data_bundle 同名；同斷言 |
| test_data_bundle SignatureTest.any_changed_byte_truncation_or_extension | ②既有 | test_data_bundle 同名 |
| test_data_bundle SignatureTest.another_key_no_signature_and_version_3 | ③補測 | test_a5_supplement.test_signature_key_and_header（無簽章、全零、他鑰、他版本表頭、空） |
| test_data_bundle SignatureTest.the_verify_key_is_not_taken_for_the_bundle_key | ③補測 | test_data_bundle 同名＋test_a5_supplement.test_keys_of_a_wrong_length_or_form |
| test_data_bundle VersionThreeTest.a_version_4_bundle_cannot_pass_as_unsigned | ②既有 | test_data_bundle.VersionThreeTest 同名 |
| test_data_bundle PublishTest.allow_list_is_what_the_owner_permitted | ②既有 | test_data_bundle.PublishTest 同名；同斷言 |
| test_data_bundle PublishTest.empty_missing_or_damaged_files_send_nothing | ①靜態 | 空與缺：test_data_bundle 同名；表頭被改：test_a5_supplement.test_a_data_file_with_an_altered_header_sends_nothing；列雜湊分支僅靜態（draws.load_canonical 167-168） |
| test_data_bundle BundleTest.size_limits | ③補測 | test_crypto_access.test_opaque_bytes_over_a_limit_are_refused＋test_a5_supplement.test_strict_manifest、test_altered_bytes_around_the_manifest |
| test_data_bundle BundleTest.created_at_must_be_a_real_time | ①靜態 | bundle.py `parse_time` 130-139：全字串正規式後再 strptime 驗範圍；格式部分另有 test_crypto_access.test_a_time_not_written_as_the_clock_writes_it_is_refused。不存在的日期未實跑 |
| test_data_bundle BundleTest.reader_refuses_a_bundle_dated_ahead_of_now | ①靜態 | bundle.py `_window` 230-232、`_parse` 264-265；超前包未實跑（不編造時間） |
| test_data_bundle BundleTest.source_records_round_trip | ④實機 | O1：真實來源紀錄往返。靜態：pack 174-182、`_parse` 268-273 |
| test_data_bundle BundleTest.bad_source_records_are_refused_both_ways | ①靜態 | provenance.is_valid 32-40；`_check_sources` 149-151 由 pack 174 與 `_parse` 268-273 共用 |
| test_data_bundle BundleTest.only_the_two_known_members | ③補測 | test_crypto_access.test_pack_refuses_a_cut_key_commit_or_member_list＋test_a5_supplement.test_only_the_known_members |
| test_data_bundle BundleTest.daily_files_may_be_there_or_not | ③補測 | test_a5_supplement.test_daily_files_one_or_both_and_bad_reasons、test_left_out_reasons_come_back_and_a_signed_bundle_grows_old；test_crypto_access.test_a_reason_for_a_left_out_file_must_fit。只有表頭的檔 |
| test_data_bundle BundleTest.strict_manifest | ③補測 | test_a5_supplement.test_strict_manifest、test_altered_bytes_around_the_manifest（真實包改後以同一金鑰重簽）。深層巢狀僅靜態：`_parse` 捕捉 RecursionError |
| test_data_bundle SignatureTest.manifest_and_members_are_bound_together | ③補測 | test_a5_supplement.test_parts_of_two_signed_bundles_cannot_be_mixed（簽章互換）＋逐位元組翻轉。成員互換需不同列內容，僅靜態：簽章涵蓋 HEADER＋整個 body（bundle.py 187、241-244） |
| test_data_bundle SignatureTest.size_and_time_limits_hold_for_a_signed_bundle | ①靜態 | 超前分支僅靜態（bundle.py 264-265）；超限與過舊有實跑：test_crypto_access 與 test_a5_supplement.test_left_out_reasons_come_back_and_a_signed_bundle_grows_old |
| test_data_bundle VersionThreeTest.the_app_refuses_it | ③補測 | test_a5_supplement.test_signature_key_and_header（無簽章 body 即第 3 版明文形式）。未用舊版實際產物 |
| test_data_bundle PublishTest.pack_then_put_cannot_skip_the_check | ②既有 | test_data_bundle.TemplateTest＋test_crypto_access.test_the_seal_cannot_be_passed_from_outside |
| test_data_bundle PublishTest.every_other_source_is_refused | ①靜態 | publish.py `_checked` 78-81：used - CLOUD_TRANSFER_ALLOWED 非空即拒。需他來源的列，不可造 |
| test_data_bundle PublishTest.one_refused_row_in_either_file_stops_everything | ①靜態 | publish.py 134 先檢查全部 MEMBERS 才到 149-151；test_crypto_access.test_only_publish_seals_and_it_checks_before_it_sends（靜態順序） |
| test_data_bundle PublishTest.allowed_made_up_source_round_trips | ④實機 | O1：放行來源的真實列發布往返 |
| test_data_bundle PublishTest.each_file_has_its_own_sources | ①靜態 | publish.py `_checked` 只用 CLOUD 清單、`_checked_daily` 85-107 只用 DAILY 清單。正向見 O1 |
| test_data_bundle PublishTest.a_bad_daily_file_is_left_out_with_its_reason | ①靜態 | publish.py 85-107、136。表頭與超限有實跑：test_a5_supplement.test_daily_files_that_are_left_out_say_why；壞列分支僅靜態（daily.check_rows 120-134） |
| test_data_bundle PublishTest.a_new_daily_row_is_sent_and_nothing_else_of_that_source | ④實機 | O2：NAS 連續兩次發布（unchanged）與每日新列。靜態：publish.py 140-148 只帶過濾後的來源紀錄 |
| test_data_bundle PublishTest.a_source_switched_off_or_not_allowed_is_not_sent | ①靜態 | publish.py 85-107：停用或未放行不進 members |
| test_data_bundle PublishTest.the_mark_of_the_version_before_sends_again | ①靜態 | publish.py 140-144：mark 不同即重送。O2 可附帶觀察 |
| test_data_bundle PublishTest.source_facts_of_the_manifest_go_along | ④實機 | O1：比對包內來源紀錄與真實 manifest.jsonl。靜態：publish.py 146-148 |
| test_data_bundle PublishTest.command_line_refuses_with_exit_2 | ③補測 | test_a5_supplement.test_the_command_line_refuses_with_exit_2（拒絕原因是無列；同一 except 分支 data_cli.publish_cmd） |
| g8_test_data_bundle PublishTest.an_allowed_source_round_trips | ④實機 | O1 |
| test_data_github_store StoreTest.host_is_fixed_and_settings_are_checked_before_any_request | ①靜態 | githubstore.py 35-36、91-99：建構時驗庫名與權杖格式，無請求；test_data_github_store.StoreTest 同名（只驗固定主機） |
| test_data_github_store ComposeTest.publish_settings_are_optional_and_hold_no_value | ②既有 | test_data_github_store.ComposeTest；斷言相同 |
| test_data_github_store StoreTest.request_headers | ①靜態 | githubstore.py 101-104、130-133；USER_AGENT 常數不含專案或人名。實際請求見 O3 |
| test_data_github_store StoreTest.a_redirect_is_never_followed | ①靜態 | githubstore.py 82-84、143-144；標準庫 redirect_request 回 None 即不跟；test_crypto_access.test_one_request_one_host_no_redirect（靜態） |
| test_data_github_store StoreTest.writer_refuses_a_repository_that_is_not_private | ①靜態 | githubstore.py `_write` 182 起：private is True 且 full_name 相符，才到 PUT |
| test_data_github_store StoreTest.writer_refuses_the_public_code_repository | ①靜態 | githubstore.py `GitHubWriter.__init__` 164-165；庫名規則另有 test_crypto_access.RepositoryNameTest |
| test_data_github_store EndToEndTest.publish_then_a_browser_brings_it | ④實機 | O2＋O4 |
| test_data_github_store FloorTest.it_only_moves_forward_across_threads | ②既有 | test_crypto_access.ReplayTest.test_two_real_packs_the_floor_only_moves_forward（同性質；相異時間值只有兩個） |
| test_data_github_store FloorTest.a_minimum_before_any_bundle_is_refused | ①靜態 | reader.py `MemoryFloor` 29-34（格式與 EARLIEST_MINIMUM） |
| test_data_github_store PublishTest.refused_while_transfer_is_not_authorised | ①靜態 | data_cli.publish_cmd：清單空時回 2、不寫狀態檔；publish 在 put 前拒絕 |
| test_data_github_store PublishTest.a_failure_is_reported_without_secrets_and_sent_again | ④實機 | O2。靜態：data_cli.publish_cmd 只對 BundleError/OSError 附訊息；githubstore 119-122 訊息只含狀態碼 |
| test_data_github_store PublishTest.a_source_outside_a_non_empty_allow_list_is_a_failure | ①靜態 | data_cli.publish_cmd 的 TransferDenied 分支回 1 並寫 ok:false |
| test_data_github_store PublishTest.another_target_is_not_unchanged | ①靜態 | publish.py 140-142：mark 含 target |
| test_data_github_store NasPublishTest.publish_runs_only_when_configured_and_a_refusal_is_no_failure | ①靜態 | nas_run.py `run_once` 141 起、`publish` 166 起、`_publishes` |
| test_ui_health HealthLoaderTest.problems_carry_nothing_else | ③補測 | test_ui_health 同名＋test_a5_supplement.test_a_health_problem_of_a_damaged_file_carries_nothing_else |
| test_ui_local_data LoaderTest.unset_variable_looks_nowhere | ②既有 | test_ui_local_data.LoaderTest 同名 |
| test_ui_local_data LoaderTest.only_a_loopback_server_reads_the_data | ②既有 | test_ui_local_data.LoaderTest 同名（非 loopback 不讀）。loopback 讀到實際列的正向屬功能面，未核 |
| test_ui_local_data AppTestWithLocalData.server_open_to_other_machines_loads_nothing | ②既有 | test_ui_local_data.AppTestWithLocalData 同名（AppTest，非瀏覽器） |
| test_ui_local_data AppTestWithLocalData.unset_variable_keeps_the_public_app_unchanged | ②既有 | 同名；內容相同 |
| test_ui_local_data LoaderTest.read_errors_do_not_escape | ③補測 | test_a5_supplement.test_a_read_error_of_the_system_does_not_escape（Linux） |
| test_ui_local_data LoaderTest.downloads_hold_no_draw_data | ①靜態 | records.from_result 39-48 不複製 request['history']。真實列未實跑 |
| test_ui_remote_data RemoteTest.same_pages_as_with_local_data_and_nothing_is_stored | ④實機 | O4 |
| test_ui_remote_data RemoteTest.a_visitor_without_a_bundle_sees_none_on_any_page | ④實機 | O4（第二個瀏覽器） |
| test_ui_remote_data RemoteTest.when_access_ends_the_draws_and_their_results_go | ④實機 | O4（登出、撤權杖、移除檔案）。靜態：test_crypto_access.AccessEndsTest |
| test_ui_remote_data RemoteTest.a_real_pass_ratio_entry_is_dropped_when_access_ends | ①靜態 | remote.py `_drop` 263-265 依鍵尾分辨；test_crypto_access.test_counts_made_with_history_are_told_apart |
| test_ui_remote_data RemoteTest.the_local_directory_is_not_a_fallback | ①靜態 | local_data.current 142-156：remote 成立即回傳，不落到本機；test_crypto_access.test_one_setting_alone_is_an_error_and_no_local_fallback（只設一項的情形） |
| test_ui_remote_data ReceiveTest.forged_messages | ①靜態 | remote.py `receive` 268-303；密碼學拒絕另有 test_a5_supplement.test_signature_key_and_header。receive 本身未實跑 |
| test_ui_remote_data ReceiveTest.the_claimed_delay_is_only_shown | ①靜態 | remote.py 278-284：只收 0 < int <= MAX_LATE，不影響資料與期限 |
| test_ui_remote_data ReceiveTest.replay | ①靜態 | remote.py 294-295：驗章後才 advance；reader.py 22-43 跨工作階段共用下限；test_crypto_access.ReplayTest。重啟後只剩固定最低時間（頁面已載明） |
| test_ui_remote_data ReceiveTest.sessions_do_not_see_each_other | ④實機 | O4。靜態：test_crypto_access.SecretTest（無快取、無 global） |
| test_ui_remote_data ReceiveTest.twelve_hours_at_most | ①靜態 | remote.py `current` 306-322；`since` 只在接受時設定 |
| test_ui_remote_data SettingsTest.all_three_settings_or_nothing | ①靜態 | remote.py `_settings` 236-247；只設一項與公開庫名有實跑（test_crypto_access.SettingsRefusalTest）；壞最低時間與壞公鑰分支需真實庫名，未實跑 |
| test_ui_remote_data SettingsTest.a_secret_left_in_the_settings_stops_it | ③補測 | test_a5_supplement.LeftoverSecretTest（每個名稱放產生器金鑰作值，及空的 auth 段；AppTest）。L-A07 若認放在權杖名稱下屬假權杖，撤該子項。巢狀段落與權杖字首由 #160 修正及其 test_crypto_access 檢查處理 |
| test_ui_remote_data SettingsTest.nothing_private_is_shown_or_logged | ④實機 | O4（成功載入後的畫面、伺服器與平台日誌）。靜態：test_crypto_access.SecretTest |
| g8_test_ui_remote_data RemoteTest.when_access_ends_the_bundle_and_data_results_go | ①靜態 | remote.py `_drop` 250-265，`receive` gone 分支 273-277；test_crypto_access.AccessEndsTest |
| test_ui_update_overview RunStateTest.strict_reading_of_a_bundle_record | ③補測 | test_a5_supplement.test_an_altered_run_record_is_refused |

## 乙：其餘（初分，未覆核）
| 原檢查 | 類 | 依據與限制 |
|---|---|---|
| test_data_acceptance AcceptanceTest.end_to_end_is_repeatable_and_aggregate_only | ④實機 | O1。靜態只能看到：owner_acceptance.py `_health` 129-147 以固定欄位清單取值 |
| test_data_acceptance AcceptanceTest.a_damaged_period_cell_never_reaches_the_report | ①靜態 | `_health` 139-146 以正規式過濾期別；`_calendar_evidence` 114；quality.segments 只收 9 碼。限制：直接改檔並重算列雜湊的日期欄不在此保證內 |
| test_data_acceptance AcceptanceTest.only_period_identifiers_are_listed_from_stored_data | ①靜態 | owner_acceptance.py 56-57、139-146 |
| test_data_acceptance AcceptanceTest.short_backtest_is_not_reported | ①靜態 | owner_acceptance.py `_backtest`：judged < MIN_REPORT_PERIODS 時在呼叫 walk_forward 前返回 |
| test_data_acceptance AcceptanceTest.bad_files_are_explained_without_their_content | ①靜態 | 同上首列；限制：archive.py 47、60 會帶出 ZIP 成員名稱（非儲存格） |
| test_data_acceptance AcceptanceTest.unexpected_errors_withhold_details | ③補測 | test_a5_supplement.test_unexpected_errors_withhold_details（真實 OSError、KeyError）。原檢查用 PermissionError，走同一 OSError 分支 |
| g8_test_data_acceptance AcceptanceTest.broken_and_unmatched_archives_are_explained_without_their_content | ①靜態 | owner_acceptance.py `_safe_reason` 62-68；失敗只經 `_failure`；無匯入資料時 `_game` 回 skipped；draws.py 51-192、archive.py 39-60 的訊息不插入儲存格值 |
| test_data_due PartialImportTest.unexpected_error_withholds_details | ①靜態 | update.py `_failure` 157-161：非 DataError/ArchiveError 只記類別名與 details withheld |
| test_data_due RetryTest.wrong_code_is_reported_even_when_nothing_is_due | ③補測 | test_a5_supplement.test_a_wrong_pin_stops_every_entry_before_any_command |
| test_data_nas NasRunTest.unpinned_or_changed_code_is_refused | ③補測 | test_a5_supplement.test_a_wrong_pin_stops_every_entry_before_any_command |
| test_data_official_format MemberNameTest.unsafe_name_is_still_refused | ①靜態 | archive.py `_unsafe` 18-20 與 45-47 |
| test_data_pipeline DataDirTest.repository_paths | ③補測 | test_data_pipeline.DataDirTest 同名＋test_a5_supplement.test_links_and_a_folder_that_only_starts_like_data；庫內連結同走 resolve()（data_cli.py 85-91） |
| test_data_pipeline DataDirTest.cli_refuses_before_writing | ②既有 | test_data_pipeline.DataDirTest 同名（Fetcher 以呼叫即失敗的替身監看；若 L-A07 認屬替身，改以靜態：data_cli.py main 先 check_data_dir） |
| test_data_pipeline NoRedistributionTest.repository_refuses_data_files | ③補測 | test_data_pipeline.NoRedistributionTest 同名＋test_a5_supplement.test_data_and_archive_names_are_not_allowed_in_the_repository |
| test_data_pipeline RightsMarkerTest.manifest_marks_unverified_sources | ①靜態 | store.save_raw 54-55；O1 可核對真實 manifest.jsonl |
| test_data_pipeline RightsMarkerTest.marker_survives_when_everything_is_quarantined | ①靜態 | quality.py 308-313：由全部 observations 推得，不由 clean |
| test_nas_check_store CheckStoreTest.all_good | ④實機 | O3 |
| test_nas_check_store CheckStoreTest.each_fault_is_named | ①靜態 | owner_pc.py 305-325、343-392；故障無法在真實帳號安全製造 |
| test_nas_check_store CheckStoreTest.the_life_of_a_token_is_told_but_never_counted_as_a_pass | ①靜態 | owner_pc.py `lifetime` 328-340，不在 results 內。O3 可觀察 |
| test_nas_check_store CheckStoreTest.what_cannot_be_read_does_not_pass | ①靜態 | owner_pc.py `verdict`/`may_write`/`only_sees`/`only_contents` 301-325；只有 PASS 計數 |
| test_nas_check_store CheckStoreTest.what_the_owner_types | ①靜態 | owner_pc.py 343-356：庫名、權杖格式在任何請求前檢查 |
| test_nas_check_store CheckStoreTest.fetching_the_bundle_with_the_read_token | ④實機 | O3（--save）。靜態：take 395-407，xb 不覆寫 |
| test_nas_install CommandTest.files_in_the_folder_do_not_stand_in_for_modules | ③補測 | test_a5_supplement.test_planted_modules_do_not_stand_in（靜態字串＋空檔；行為部分只偵測得到改回以路徑匯入 nas_run） |
| test_nas_install CheckTest.changed_code_or_snapshot_list | ①靜態 | 程式碼被改有實跑：test_a5_supplement.test_a_delivered_code_tree_altered_by_one_byte_is_refused；快照清單與未交付僅靜態：install.py `snapshot_source` 342-356 |
| test_nas_install CommandTest.only_files_the_digest_covers_are_deployed | ③補測 | test_a5_supplement.test_only_python_files_are_deployed_and_no_link |
| test_nas_install CommandTest.real_run_reports_failure_and_hides_our_variables | ③補測 | test_a5_supplement.test_a_child_gets_none_of_our_variables_and_a_failure_is_told |
| test_nas_install PublishingTest.secrets_are_not_kept_where_others_can_read_them | ①靜態 | install.py `publish_on` 732-750：問權杖前與寫入後各呼叫 root_only，失敗即 publish_off |
| test_nas_install PublishingTest.every_account_but_root_is_known | ③補測 | test_a5_supplement.test_every_real_account_but_root_is_known。限制：只讀 /etc/passwd |
| test_nas_install PublishingTest.reading_is_really_tried | ①靜態 | install.py `root_only` 458-481：逐帳號 seteuid 後實際 open。root 環境有 test_a5_supplement.test_settings_others_could_read_are_refused（CI 非 root 會 skip）；ACL 情形未實跑 |
| test_nas_install AutoTest.publishing_stays_off | ①靜態 | install.py `auto` 569 起、`send_again` 634 起：無發布設定即 off |
| test_nas_one_key ReportTest.values_are_written_anew | ③補測 | test_nas_one_key 同名＋test_a5_supplement.test_a_report_time_is_written_anew_or_dropped |
| test_nas_one_key ReportTest.nothing_planted_comes_out | ①靜態 | owner_report.py 40-57 與 `text`：只輸出固定詞彙、整數、十六進位摘要與重寫時間 |
| test_nas_owner_pc OwnerPcTest.refusals_hand_over_nothing | ③補測 | test_a5_supplement.test_prepare_hands_over_nothing_when_it_refuses |
| test_nas_owner_pc BackupTest.key_can_only_send | ④實機 | O2（backup-key 後核對 authorized_keys 那一行）。靜態：owner_pc.py 250-268 |
| test_nas_owner_pc BackupTest.unsafe_arguments | ③補測 | test_a5_supplement.test_unsafe_backup_arguments_start_no_program |
| test_check_repo GateTest.rejects_disallowed_files | ③補測 | test_a5_supplement.test_data_and_archive_names_are_not_allowed_in_the_repository；check_file 先呼叫 is_allowed |
| test_check_repo GateTest.rejects_secret_shapes | ①靜態 | check_repo.py SECRET_PATTERNS 54-69（不造假權杖字串，未實跑） |
| test_check_repo GateTest.unquoted_config_and_url_secrets | ①靜態 | check_repo.py 74-79（未實跑） |
| test_check_repo GateTest.unquoted_prefixes_still_match | ①靜態 | check_repo.py 76-79（未實跑） |
| test_check_repo GateTest.url_credentials | ①靜態 | check_repo.py 54-72（未實跑） |
| test_check_repo GateTest.bare_session_id_and_case_variants | ①靜態 | check_repo.py 82-84；兩則真實舊訊息的大寫形式有實跑：test_a5_supplement.test_two_real_old_messages_are_found_without_the_exception_list |
| test_check_repo GateTest.commit_history_is_scanned_below_head | ①靜態 | 讀到 HEAD 以下有實跑：test_a5_supplement.test_the_commit_log_reaches_below_head；偵測見上列 |
| test_check_repo GateTest.main_reports_commit_messages | ①靜態 | check_repo.main：errors += scan_messages(commit_log(root)) |
| test_check_repo GateTest.quoted_key_and_session_link | ①靜態 | 連結部分同 test_two_real_old_messages…；引號金鑰僅靜態 |
| test_ui_records RecordsTest.formula_injection_is_rejected_and_neutralised | ③補測 | test_a5_supplement.test_an_altered_export_with_a_formula_is_refused |
