# D-091 C1 的 25 項：合規補回情形（T-50）

檢查：`tests/unit/test_c1_restored.py`。25 項依 [L-A07 分級](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8089640714) 的分級規則重現，邊界依 D-089、D-090。**清冊列類與[件數](README.md)未改，下列原檢查在 L-A07 稽核前仍列未驗。**

| 結果 | 項數 |
|---|---|
| 同一斷言（輸入底稿改為產品真實產物） | 13 |
| 部分 | 5 |
| 無法合規補回（其中 3 項另附靜態或樣式檢查，不算補回） | 7 |

輸入：正式引擎剛產生的票券與其匯出檔、產品寫出的設定檔、上述檔案的改動副本、實際不合法的參數值、本機真實被拒的連線、`ssh-keygen` 現產金鑰、真實檔案權限。

## 同一斷言（13）
| 原檢查 | 本次檢查 | 與原檢查的差別 |
|---|---|---|
| ProfileFileTest.test_rejected_files | SettingsFileTest.test_rejected_files | 19 種壞檔由產品匯出檔改成 |
| RecordsTest.test_old_settings_are_refused_with_a_reason | RecordFileTest 同名 | 舊參數名改在真實匯出檔上 |
| RecordsTest.test_bad_rows_are_reported_and_good_rows_kept | RecordFileTest 同名 | 7 種壞列改自真實匯出的票券列（不是開獎列） |
| RecordsTest.test_file_level_limits | RecordFileTest 同名 | 8 種壞檔同原類型；另加副檔名不符的非空檔 |
| RecordsTest.test_bad_json_records | RecordFileTest 同名 | 好筆與 6 個壞筆改自真實匯出檔 |
| ReceiveTest.test_messages_that_say_nothing | SessionMessageTest 同名 | 在 AppTest 的真實 session 執行，無替身、無設定 |
| UploadGuardTest.test_session_bytes_cap_evicts_own_oldest | UploadLimitTest 同名 | 內容是真實匯出檔重複截長；識別碼用 uuid4 |
| UploadGuardTest.test_session_file_count_evicts_oldest | UploadLimitTest 同名 | 同上 |
| UploadGuardTest.test_oversized_file_rejected_and_others_kept | UploadLimitTest 同名 | 超長檔名取自匯出檔文字 |
| UploadGuardTest.test_global_cap_spans_sessions_and_keeps_own_files | UploadLimitTest 同名 | 同上 |
| UploadGuardTest.test_global_file_count_cap | UploadLimitTest 同名 | 同上 |
| CommandTest.test_unknown_command | InstallerCommandTest 同名 | 摘要改用本庫實算值 |
| LinkTest.test_a_dangling_link_is_no_obstacle | DanglingLinkTest 同名 | chown 一律實際呼叫並觀察；非 root 時群組改給自己的。另斷言不跟隨連結 |

## 部分（5）
| 原檢查 | 本次檢查 | 蓋到哪裡 | 仍缺 |
|---|---|---|---|
| ExtraStatisticsTest.test_bad_input_is_reported_not_raised | ExtraStatisticsParameterTest 同名 | 14 個案例中 13 個（歷史改為空、`[{}]`） | 把大樂透期別交給威力彩（需開獎列） |
| ManifestTest.test_records_in_another_format_are_left_out | ManifestLineTest.test_unreadable_lines_are_left_out | 非 JSON、非物件、過深三種行整行略過 | 改一欄的 9 種：需實際取得的來源紀錄 |
| BackupTest.test_a_failure_leaves_nothing_in_the_way | OwnerPcFailureTest.test_a_refused_connection_leaves_nothing_in_the_way | 連線失敗：結束碼、只留紀錄、紀錄為失敗 | 快照損壞、傳到一半中斷、排除後成功：需實機 NAS |
| BackupTest.test_a_backup_in_use_is_not_taken_for_damaged | OwnerPcFailureTest.test_a_folder_that_cannot_be_read_is_not_called_damaged | `damage()` 對真實讀不到的資料夾、清單丟出 PermissionError | `backup()` 整段不改名、忙碌一次後成功：需真實快照 |
| BackupTest.test_key_refused_by_the_nas | OwnerPcFailureTest.test_a_key_that_cannot_be_registered_points_to_the_manual_backup | 連線失敗時結束碼 1、提示手動備份 | NAS 拒絕金鑰、authorized_keys 權限、無家目錄：需實機 |

## 無法合規補回（7）
| 原檢查 | 理由 | 附帶檢查（不算補回） |
|---|---|---|
| ManifestTest.test_import_times_in_another_format_are_not_shown | 需要改開獎資料列 | 無 |
| ViewsTest.test_mixed_sources_and_hostile_source_name | 需要虛構來源的開獎資料列 | 無 |
| RunTest.test_wrong_sudo_password_or_lost_connection | 需假 SSH、sudo 與 GitHub 回應 | 無 |
| RunTest.test_not_let_in_or_damaged_on_the_way | 同上 | 無 |
| PublishingTest.test_a_mistyped_publish_setting_changes_nothing | `publish_on` 需已安裝的 NAS（真實 Docker）與 root；以假 Docker 或手造安裝狀態才到得了 | 三個欄位格式拒絕實際壞值（樣式） |
| ReceiveTest.test_an_oversized_text_is_not_decoded | 需先通過部署設定，而設定要真實私人庫名；用虛構庫名不合規 | 靜態：長度檢查在解碼之前 |
| ReceiveTest.test_a_refused_bundle_is_remembered_so_that_it_is_not_sent_again | 同上 | 靜態：拒絕時記下已看過 |
