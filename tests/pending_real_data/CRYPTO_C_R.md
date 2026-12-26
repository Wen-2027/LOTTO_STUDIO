# C、R 組補核證（密文包、私人庫與接收端）

分組見 [GROUPS](GROUPS.md)。本檔只說明 `tests/unit/test_crypto_access.py` 補到哪裡；**清冊判定與件數未改，下列原檢查仍列未驗（發布阻擋）**，是否改列由 L-A07 核證後決定。「部分」表示只蓋到原檢查的一部分，不主張等效；「靜態」是讀原始碼結構，不是執行行為。

輸入：正式產生器的金鑰、只有表頭的資料檔、本庫 HEAD、系統時間、實際打包後截斷的值、不透明位元組、本庫真實庫名與其錯誤寫法。沒有伺服器回應、權杖、假 session、mock 代用回傳或手打時間。

## C 組：密文包與發布許可
| 原檢查（檔內類別.方法） | 本次覆蓋 | 仍缺 |
|---|---|---|
| BundleTest.test_size_limits | 部分：成員、密文、明文超限以不透明位元組被拒 | 資訊清單超限 |
| BundleTest.test_created_at_must_be_a_real_time | 部分：真實時間截斷或換格式被拒 | 格式正確但不存在的日期 |
| BundleTest.test_only_the_two_known_members | 部分：少一個、多一個成員被拒 | 包內重排（需手造清單） |
| BundleTest.test_daily_files_may_be_there_or_not | 部分：只有表頭的每日檔往返；不合的略過原因被拒 | 含列的每日檔；實際略過原因的往返（需真實發布） |
| BundleTest.test_strict_manifest | 無新增 | 需手造資訊清單 |
| BundleTest.test_reader_refuses_a_bundle_dated_ahead_of_now | 靜態：`created > latest` | 未實測（不編造時間做不出超前包） |
| BundleTest.test_source_records_round_trip、test_bad_source_records_are_refused_both_ways | 無新增 | 需實際取得的來源紀錄 |
| StoreTest（C 組）.test_get_put_and_replace、test_failed_write_keeps_the_old_bundle | 部分：原子寫入覆蓋與失敗保留舊檔（以實際拒絕的參數） | 經 `put()` 的寫入需放行的真實列 |
| StoreTest（C 組）.test_size_limit_both_ways | 部分：讀取端 | 寫入端 |
| PublishTest.test_pack_then_put_cannot_skip_the_check | 部分：封印與子類被拒；靜態：只有 publish() 建立、先檢查後送 | 真實列 |
| PublishTest 其餘（來源逐列許可、每日檔、狀態標記、命令列） | 靜態：`_checked` 兩個拒絕在回傳之前 | 需 NAS 真實資料 |
| VersionThreeTest 三項 | 無新增 | 需實際第 3 版包（NAS 舊版產物） |

## R 組：私人庫、權杖、接收端
| 原檢查 | 本次覆蓋 | 仍缺 |
|---|---|---|
| 庫名與公開程式庫限制（StoreTest.test_writer_refuses_the_public_code_repository） | 部分：`check_repo_name` 實際拒絕；建構子的拒絕僅靜態 | 需實際簽發的寫入權杖 |
| StoreTest.test_writer_refuses_a_repository_that_is_not_private、test_writer_creates_then_updates_one_file、test_writer_refetches_once_on_a_conflict | 靜態：先驗私人再 PUT、帶 sha、只有 GET／PUT | 需實際權杖與私人庫；衝突分支需實際發生 |
| StoreTest.test_request_headers、test_a_redirect_is_never_followed | 靜態：單一主機、不跟轉址、授權標頭不隨轉址 | 實際請求 |
| StoreTest 重試、等候、無回應、半個回應 | 無新增 | 需實際發生的服務回應 |
| 不記錄秘密（SettingsTest.test_nothing_private_is_shown_or_logged、發布失敗訊息） | 部分：拒絕設定的畫面不含庫名、公鑰、金鑰；靜態：無日誌呼叫、錯誤訊息插值清單 | 成功載入後的畫面與伺服器日誌；平台日誌（需雲端） |
| SettingsTest.test_a_secret_left_in_the_settings_stops_it | 部分：真實金鑰放環境變數或 secrets 區段內（`AppTest` 注入）；各層名稱以函式驗；權杖開頭規則僅靜態 | 磁碟上的 secrets 檔、實際權杖 |
| SettingsTest.test_all_three_settings_or_nothing、RemoteTest.test_the_local_directory_is_not_a_fallback | 部分：只設一項即停、不退回本機目錄 | 有效設定需實際私人庫名 |
| 撤權清除（RemoteTest.test_when_access_ends_*、test_a_real_pass_ratio_entry_is_dropped_when_access_ends） | 靜態：各拒絕路徑呼叫清除、清除清單（收集直接、別名、屬性與 update 寫入）、瀏覽器端順序 | 需實際權杖撤銷、瀏覽器與雲端 |
| ReceiveTest.test_twelve_hours_at_most | 靜態 | 12 小時實測 |
| ReceiveTest.test_replay、FloorTest 兩項 | 部分：兩個實際時刻的包、多執行緒只進不退、缺最低時間被拒；靜態：驗章後才推進 | 早於 2026-12 的最低時間；瀏覽器端下限 |
| ReceiveTest 其餘（偽造訊息、過大文字、延遲宣告、跨工作階段隔離） | 無新增 | 需實際瀏覽器工作階段 |
| nas_check_store 各項 | 靜態：固定主機、不印權杖與金鑰 | 需實際簽發的唯讀與寫入權杖 |

L-A07 [PR #152](https://github.com/Wen-2027/LOTTO_STUDIO/pull/152) 覆核：`AppTest` 的設定拒絕可列可執行（執行真實 APP，但不是瀏覽器或雲端，不得記為實機通過）；只過長度閘門的全零位元組不算手造檔案內容。

## 靜態清除清單看不到的地方
- 元件以 `key=` 建立的工作階段項目，以及改動既有項目的內容（如對 `records` 追加）。
- 執行時才組出的鍵只按檔名與寫法逐一列出；它們是 `w_` 開頭的元件值，係讀碼得知。

## 撤權與秘密檢查的既定行為
- 撤權後保留 `backtest_runs`：多重比較計數（回測設定與首末期別），不含開獎號碼；清掉會使回測門檻變鬆。`records` 與期別下拉值同樣保留，不含開獎號碼。
- 秘密檢查涵蓋 secrets 各區段的固定名稱、`auth`，以及以 `github_pat_`、`ghp_` 開頭的值。仍查不到：換名字的金鑰、其他開頭的權杖、夾在字串中段的權杖、環境變數中換名字的權杖。
