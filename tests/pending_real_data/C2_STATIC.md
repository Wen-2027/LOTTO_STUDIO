# C2「可有條件放行候選」46 項：逐分支靜態核證紀錄（T-59、D-091）

交 L-A07 核證。**本檔是讀碼紀錄：沒有執行任何原檢查，沒有任何一項因此放行、改列或算已驗；清冊件數不變。** 凍結雜湊不是替代證據。分級依據：[L-A07 分級第一批](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8089640714)；放行條件：[L-A00 分級核證裁定](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8089568577)。

- 讀碼基準：`next` 1fdb5f3。NAS 現用版本是 befb076；`src/lotto_studio/data`、`nas_run.py`、`owner_pc.py`、`owner_report.py` 與基準相同，`install.py` 只差 DSM 工作名稱解析兩行。
- 46 項的取法：分級留言的規則套到 `CHECKS_*.md`，C 級 71 項扣掉 C1 25 項。C1 的「一鍵密碼錯誤與登入失敗」對到哪兩個一鍵檢查是本檔推定（`test_wrong_sudo_password_or_lost_connection`、`test_not_let_in_or_damaged_on_the_way`），請 L-A07 確認。
- 原檢查內容見同目錄 `frozen_*.py`，各項標的行號即該檔行號。

## 結論

| 群組 | 項數 | 建議移出 | 保留候選 |
|---|---|---|---|
| 一、來源暫時錯誤與停讀顯示 | 14 | 7 | 7 |
| 二、私人庫暫時錯誤與衝突 | 5 | 1 | 4 |
| 三、匯入例外分支 | 6 | 1 | 5 |
| 四、NAS 安裝／一鍵故障分支 | 21 | 9 | 12 |
| 合計 | 46 | 18 | 28 |

移出的理由分兩類：屬核心（停讀、資料完整性、不影響其他專案、權限、防傳錯資料），或讀碼看到缺陷。移出者維持未驗與發布阻擋。

## 讀碼發現的缺陷（均未修改、未執行重現）

| 編號 | 位置 | 內容 | 條件與嚴重度 |
|---|---|---|---|
| F1 | `data/update.py:336-360` | 主管機關回 403 後，停讀紀錄要到第 359-360 行的 `finally` 才寫；第 352 行 `years_with_gaps` 若先丟例外（觀測檔雜湊不符），停讀不會寫入，之後每個排程都再問一次已拒絕的站 | 需「拒絕」與「本機觀測檔損壞」同時發生；中 |
| F2 | `deploy/nas/nas_run.py:205`（216 同） | `due` 檢查逾時丟 `TimeoutExpired`，不在 `try` 內，該次完整更新（含年度檔）被略過（之後的每日頁時點仍會喚醒）。與 SPEC.md:367「檢查本身失敗時照常更新」及第 204 行註解不符 | 需 `due` 超過 `LOTTO_RUN_TIMEOUT`（預設 1800 秒）；低 |
| F3 | `scripts/data_cli.py:94-113、116-125、128-145` | 手動指令 `probe`、`index`、`years` 不看 `request_hold.json`，拒絕等待期間仍會發請求。`update.py:21-23` 的說明是「下次開獎到期前什麼都不請求」 | 只有人手動執行時；排程只跑 `update`；低到中 |
| F4 | `ui/local_data.py:163-169` | 雲端（資料包）模式的健康頁不設 `daily_halted`，資料包也不帶停讀狀態，正式 APP 永遠不會顯示「每日來源已停止」；要等到缺期或過期才看得出 | 每日來源一停即發生；中 |
| F5 | `deploy/nas/install.py:383-386` | 兩次 `os.replace` 之間若斷電或被殺：`nas.env` 不存在、`nas.env.new` 還在。`rollback` 停掉更新服務並刪待用設定，之後回報「尚未安裝」；重新安裝時 `write_settings`（313 行）讀不到舊檔，發布設定遺失 | 極窄時間窗；低 |

另兩點會影響分級表原列的替代證據：

- C2-1 原列「NAS 真實 503×4：有限重試與記錄」（[#139](https://github.com/Wen-2027/LOTTO_STUDIO/issues/139) 的 `更新` 4 行）出自升級前的 aa02f2c。現版每日來源啟用時 `due` 不會回 3（`data_cli.py:269-274`），`nas_run.py:216` 第一輪就跳出，**同夜重試已不存在**。該紀錄只能證明「503 有記成 failed」。
- #139 的 `監看 no_task` 是舊解析（befb076）讀不到實機 DSM 輸出；修正（089720a，#141）未部署、未在實機驗過。

## 共用的補驗作法

- 保存（留在 NAS 或 Owner 私人電腦，不進公開庫）：`data/` 下的 `daily_log.jsonl`、`daily_stop.json`、`update_log.jsonl`、`request_hold.json`、`import_failures.json`、`publish_state.json`、`manifest.jsonl`、`raw/`；`docker logs` 輸出；當時版本 SHA。
- 重放：L-A02 在私人電腦以同版本程式、保存下來的原始位元組與時間執行對應函式，L-A07 核對。不改寫任何位元組或時間。
- **限制**：現行程式不保存錯誤回應的內文與標頭（只記訊息與算出的 `until`）；含權利字樣的頁面依設計不保存（`daily.py:335-337`）。逾時、斷線、HTTP 錯誤只能以實際發生時的紀錄佐證，多半**無法原樣重放**。

## 一、來源暫時錯誤與停讀顯示（14）

檔案簡寫：`daily`＝`data/daily.py`、`update`＝`data/update.py`、`fetch`＝`data/fetch.py`、`cli`＝`scripts/data_cli.py`。

### C2-01 DisplayTest.test_a_stop_is_shown（daily:483）—建議移出（F4）
- 目的：來源拒絕後健康頁顯示「每日來源已停止」，人工解除後消失。
- 分級：原列中低。讀碼發現雲端模式不顯示，移出。
- 靜態證據：停止寫入 `daily.py:347-364`、`288-290`；判定 `daily.py:234-245`；解除 `293-299`。顯示只在本機模式成立：`local_data.py:188-190` 設 `daily_halted`，`health_view.py:98-99` 顯示；`local_data.py:163-169` 的資料包路徑沒有設。
- 未實測：整條停讀到畫面。
- 影響：正式 APP 看不到停讀。
- 補驗：修正前無法補驗；修正後用實際停讀發生時的資料目錄開本機與雲端健康頁。

### C2-02 CommandTest.test_a_broken_log_or_file_never_holds_up_the_yearly_files（daily:564）—保留
- 目的：每日來源的紀錄或資料檔壞掉、或任何內部錯誤，年度檔照常更新，`status` 回 1。
- 分級：中。最壞情況是每日來源停用或年度更新晚一輪，不改資料列。
- 靜態證據：(1) `cli:200-209` 以 `except Exception` 包住整個每日路徑，之後 `210-214` 一定執行年度更新（`--retry` 除外）。(2) 紀錄讀不到：`daily.py:239-244` 回 `unreadable`，`cli:311-315` 列 `daily_unreadable`。(3) 無時區的時間：`daily.py:212-213` 補 UTC。(4) 資料檔壞：`daily.py:143-149` 回原因，`cli:306-307` 列 `daily_skipped_*`；`run()` 在 `daily.py:328` 用會丟例外的 `load`，請求前就失敗，不計次也不發請求。
- 未實測：四種壞法的實際執行；`due` 在非 `OSError` 錯誤下的結束碼。
- 影響：健康頁或 `status` 訊息不清。
- 補驗：實際出現 `daily_unreadable` 或 `daily_skipped_*` 時保存 `daily/` 與紀錄，核對同一輪 `update_log.jsonl` 有年度結果。

### C2-03 CommandTest.test_status_names_a_damaged_daily_file（daily:623）—保留
- 目的：每日檔損壞或超大時 `status` 指名原因。
- 分級：低。只影響訊息；該檔不被採用。
- 靜態證據：`daily.py:145` 只讀 `MAX_DAILY+1`；`122-123` 超過回 `size`；`125-133` 解析或列雜湊（`draws.py:167-168`，雜湊欄在最後一欄，截斷即不符）失敗回 `unreadable`；`cli:306-307` 列出。
- 未實測：兩種損壞的實際輸出。
- 影響：可忽略。
- 補驗：以 NAS 實際每日檔的副本截斷位元組做竄改測試（屬可接受的真實產物竄改，可改列 C1）。

### C2-04 AccessTest.test_a_requested_wait_is_logged（g8_daily:135）—建議移出（核心：停讀節奏）
- 目的：來源的 `Retry-After` 寫進紀錄的 `until`。
- 分級：分級表列 C，但 `until` 是每日來源遵守等待的唯一依據（SPEC.md:360「來源要求的等待跨期別有效」），與 A7 的 `a_longer_wait_is_kept` 是同一機制。
- 靜態證據：`fetch.py:181-187` 帶出 `retry_after`；`daily.py:358-359` 寫 `until`；`279` 讀回並延後下次讀取。
- 未實測：真實 `Retry-After`。`daily.py:364` 寫紀錄失敗時等待會遺失。
- 影響：寫錯即違反來源要求。
- 補驗：實際 429／503 帶標頭時保存 `daily_log.jsonl`。

### C2-05 FileTest.test_a_stop_is_shown（g8_daily:239）—建議移出（F4）
- 目的：`daily_halted` 有值時畫面判定顯示停止，空值不顯示。
- 分級：同 C2-01。
- 靜態證據：`health_view.py:98-99`、文字表 `41-45`，分支本身正確；但雲端路徑永遠是空值。
- 未實測：畫面。
- 影響：同 C2-01。
- 補驗：同 C2-01。

### C2-06 CommandTest.test_status_names_a_stop_until_it_is_resumed（g8_daily:326）—保留
- 目的：停讀後 `status` 列 `daily_stopped`，`daily-resume` 後解除。
- 分級：低（顯示與人工指令；停讀本身由 A7 項目守）。
- 靜態證據：`cli:313-315`；`cli:278-282` → `daily.py:293-299`（只有 `stopped` 狀態才解除，先寫 `resumed` 紀錄再刪停止檔，寫不進就不刪）。
- 未實測：實際停讀後的指令輸出。
- 影響：人工解除流程不順。
- 補驗：實際停讀時保存 `status` 前後輸出。

### C2-07 PartialImportTest.test_failure_record_clears_once_the_year_imports（due:164）—保留
- 目的：匯入失敗紀錄在該年匯入成功後清除，沒處理到的年度保留。
- 分級：低。只影響是否重抓；不改已存列。
- 靜態證據：`update.py:371-374`：`done` 為本次處理年度，`kept` 保留未處理者再併入本次失敗；讀取容錯 `204-210`。
- 未實測：跨多次執行的實際紀錄。
- 影響：某年多抓或少抓一次。
- 補驗：實際匯入失敗時保存前後兩份 `import_failures.json`。

### C2-08 RetryAfterTest.test_header_forms（due:205）—建議移出（核心：拒絕停讀）
- 目的：秒數、HTTP 日期、過去日期、看不懂的值各自的解析。
- 分級：看不懂要回無限大才會停到下一期；解析錯誤會讓等待被忽略。`RetryAfterTest` 其餘項目屬 A7。
- 靜態證據：`fetch.py:68-81`：`None`→`None`；`[0-9]{1,10}`→秒；其他交給 `parsedate_to_datetime`，失敗→`inf`；無時區補 UTC；負差取 0。長度超過 10 位的數字走日期解析。
- 未實測：各形式的實際回傳；超長字串在 NAS Python 版本的例外型別。
- 影響：可能提早再請求。
- 補驗：屬純函式合法參數，但 HTTP 日期須由系統時間產生；能否改列 C1 請 L-A07 定。

### C2-09 NewYearTest.test_without_an_answer_the_known_years_still_come_in（due:324）—建議移出（核心＋F1）
- 目的：主管機關沒回應時已知年度照常下載；403 時寫停讀、重設或亂碼時不寫。
- 分級：含「拒絕要保留」的斷言，屬 A7。
- 靜態證據：`update.py:342-344` 接住 `FetchError`／`ValueError`；`358-360` 補寫停讀；`249-264` 只有 401/403/451 或看不懂的等待才有 `ends`。缺口見 F1。
- 未實測：新年度情境整段（最早 2027 年 1 月自然發生）。
- 影響：漏寫停讀會重複請求拒絕的站。
- 補驗：2027 年 1 月由 L-A02 保存 `update_log.jsonl`、`request_hold.json`、`raw/`。

### C2-10 NewYearTest.test_probe_reports_the_agency_without_saving（due:353）—建議移出（F3）
- 目的：`probe` 回報四種結果與結束碼，不存任何東西。
- 分級：手動診斷工具；但讀碼看到它繞過停讀。
- 靜態證據：`cli:106-113` 的 OK／DENIED／FAILED 與結束碼 0／2／1；`cli:94-113` 沒有 `save_raw` 或寫檔；`main` 在檢查資料目錄前就執行它。
- 未實測：四種回應。
- 影響：人工執行時可能在等待期發請求。
- 補驗：實際執行時保存畫面輸出。

### C2-11 NewYearTest.test_the_slow_agency_gets_more_time_and_only_the_agency（due:375）—保留
- 目的：只有主管機關請求用 90 秒逾時，之後還原；錯誤訊息指名站台。
- 分級：低。最壞情況是新年度連結晚取得。
- 靜態證據：`update.py:53`、`307-316`（`try/finally` 還原）；`fetch.py:168、197` 訊息含主機與路徑。
- 未實測：實際慢回應下的逾時值。
- 影響：最新年度檔晚到。
- 補驗：2027 年 1 月保存 `update_log.jsonl` 的 `new_year` 欄。

### C2-12 RetryTest.test_timeout_counts_as_a_failure（due:774）—建議移出（F2）
- 目的：指令逾時算一次失敗，仍可重試。
- 分級：原列低。
- 靜態證據：`nas_run.py:209-213` 只接住 `run_once` 內的逾時；`205`、`216` 的 `due` 沒有接住。且重試在每日來源啟用時不會發生。
- 未實測：任何實際逾時。
- 影響：見 F2。
- 補驗：實際逾時時保存 `docker logs`。

### C2-13 RetryTest.test_stops_before_the_next_scheduled_run（due:778）—保留（現行停用路徑）
- 目的：重試不得跨到下一次排程；次數受上限限制。
- 分級：低。每日來源啟用時不可達（`cli:269-274`、`nas_run.py:216`）。
- 靜態證據：`nas_run.py:202` 以下次完整排程為期限；`208` 迴圈至多 `retries+1`；`214` 拒絕或用完即停；`220-221` 時間不夠即停；`183-189` 上限 6 次、間隔至少 30 分。
- 未實測：停用每日來源後的實際重試。
- 影響：現行無；停用每日來源才恢復。
- 補驗：停用每日來源時重新評估。

### C2-14 RetryTest.test_guard_counts_every_command_timeout（due:785）—保留（現行停用路徑）
- 目的：把每個指令的逾時都算進去，開始的重試一定跑得完。
- 分級：低，理由同 C2-13。
- 靜態證據：`nas_run.py:219-221`：有發布 4 個（update、snapshot、publish、due），否則 3 個，乘逾時加等待，`>=` 期限即停。與 `run_once`（155-163）的指令數一致。
- 未實測：逾時下的實際時程。
- 影響：現行無。
- 補驗：同 C2-13。

## 二、私人庫暫時錯誤與衝突（5）

`store`＝`data/githubstore.py`。實機證據：[#139](https://github.com/Wen-2027/LOTTO_STUDIO/issues/139) 發布、取回、比對通過，只走過成功路徑（`store:183-198`），**不支持任何錯誤分支**。

### C2-15 StoreTest.test_bounded_retry_with_backoff_and_retry_after（github_store:161）—保留
- 目的：5xx、429、無回應至多三次並退避；之後暫停請求。
- 分級：低。下一輪重送，不改資料。
- 靜態證據：`store:134-151` 三次、`max(wait, 1×2^n)`；`147-148` 429 無標頭視為 60 秒；`149` 等待超過 `max_wait`（寫入端 60）不睡；`152-153`、`119-122`、`127-129` 暫停，上限 3600。
- 未實測：全部。暫停表在行程記憶體（`store:37`），NAS 每次發布是新行程，**不跨輪**；下一輪最早約 75 分鐘後，大於 3600 秒上限。
- 影響：雲端資料晚一輪。
- 補驗：實際 429／5xx 時保存 `docker logs` 的 `FAILED: publish` 行與 `publish_state.json`。

### C2-16 StoreTest.test_a_long_wait_or_a_refusal_is_not_retried（github_store:179）—建議移出（核心：權限、撤權）
- 目的：401、403、長等待一律不重試並照要求暫停。
- 分級：401／403 是寫入權杖被撤或無權的回應；「拒絕不重試」在 `data_due` 列 A7。
- 靜態證據：`store:139-142` 401／403 立即丟出；`143-146` 3xx 與其他 4xx 立即停；`149-150` 長等待跳出。
- 未實測：真實撤權權杖。
- 影響：誤重試會違反服務限制。
- 補驗：可用實際簽發後撤銷的權杖實跑，屬可取得的真實物件。

### C2-17 StoreTest.test_no_answer_and_half_an_answer（github_store:202）—保留
- 目的：內文比宣告短視為沒回應；連不上回固定訊息。
- 分級：低。寫入端讀的只有 JSON，半截也會解析失敗（`store:174-179`）。
- 靜態證據：`store:108-112` 長度不足丟 `IncompleteRead`，`116-117` 轉狀態 0；`121-122` 訊息不含網址與權杖。
- 未實測：真實半截回應。
- 影響：雲端資料晚一輪。
- 補驗：實際發生時保存日誌。

### C2-18 StoreTest.test_writer_refetches_once_on_a_conflict（github_store:232）—保留
- 目的：409／422 重取 sha 再寫一次，兩次都衝突就失敗。
- 分級：低。寫入者只有 NAS（`publish` 持資料鎖，`cli` 的 `WRITERS`）；不是歷史資料覆寫。
- 靜態證據：`store:190-201` 迴圈上限 2，每次重新 GET 取 `sha`，非 409／422 立即跳出並丟例外；`publish.py:151-153` 失敗不寫成功標記。
- 未實測：真實衝突。
- 影響：雲端資料晚一輪。
- 補驗：實際衝突時保存日誌與私人庫提交紀錄。

### C2-19 PublishTest.test_a_run_killed_while_sending_is_sent_again（github_store:413）—保留
- 目的：傳送中被殺，下次仍會重送。
- 分級：低。
- 靜態證據：`publish.py:151-153` 只在 `store.put` 返回後寫 `publish_state.json`；`143-144` 標記相同才略過。資料或更新結果有變，標記即不同。被殺當次 `status` 不會列 `publish_failed`（沒寫到 `ok:false`）。
- 未實測：實際中斷。
- 影響：雲端資料晚一輪且當下無警示。
- 補驗：下次實際中斷後核對下一輪日誌有重送。

## 三、匯入例外分支（6）

共同：沒有任何實機證據。

### C2-20 FetchTest.test_reset_backs_off_and_gives_up（pipeline:156）—保留
- 目的：連線重置退避 2、4 秒，三次放棄。
- 分級：低。排程用 `attempts=1`（`cli:201、235`），只有手動指令會走到重試。
- 靜態證據：`fetch.py:170-197`：`OSError` 進 `190-194`，`195-196` 睡 `2**(n+1)`，`197` 丟 `FetchError`；代理拒絕通道改丟 `AccessDenied`。
- 未實測：全部。
- 影響：手動指令失敗。
- 補驗：實際斷線時保存指令輸出。

### C2-21 ArchiveTest.test_size_limit（pipeline:424）—保留
- 目的：超過解壓大小上限整包拒絕。
- 分級：低。官方年度檔遠小於上限；拒絕即不匯入。
- 靜態證據：`archive.py:9-11` 上限 200 個、單檔 20 MB、合計 100 MB；`38-39` 個數；`52` 只讀 `上限+1`；`54-55` 超過丟 `ArchiveError`；例外時不回傳任何成員。
- 未實測：超限實跑。
- 影響：該年匯入失敗。
- 補驗：實際出現 `uncompressed size over the limit` 時保存該 ZIP。

### C2-22 RobotsTest.test_many_wildcards_finish（pipeline:572）—保留
- 目的：大量 `*` 的規則能在有限時間比對完。
- 分級：低。只影響效能，不影響放行判定。
- 靜態證據：`robots.py:35-52`：各段依序 `find`，起點 `at` 只增不減、無回溯；段數受檔案大小上限限制，工作量至多段數乘路徑長（路徑是程式固定網址）。
- 未實測：計時。
- 影響：可忽略。
- 補驗：無需事件；可用計算界限覆核。

### C2-23 UpdateTest.test_failed_import_is_retried（pipeline:841）—保留
- 目的：匯入失敗的年度下次再匯入。
- 分級：低。合併冪等由其他項目守。
- 靜態證據：`download.py:120-124` 已存年度回 `kept` 仍列入 `items`；`update.py:369` 匯入全部 `items`；`353` 失敗年度不重抓但仍匯入。
- 未實測：失敗後的下一輪。
- 影響：該年資料晚到。
- 補驗：實際失敗時保存兩輪 `update_log.jsonl`。

### C2-24 UpdateTest.test_bad_plan_or_no_match（pipeline:850）—建議移出（核心：資料完整性）
- 目的：計畫對到多個或零個成員時不匯入；壞計畫檔拒絕。
- 分級：「多個成員不猜」是防止匯入錯檔的關卡，官方版面計畫（`update.py:66-68`）同樣經過。
- 靜態證據：`update.py:182-189`：多於一個丟 `DataError`，零個且該彩種已開辦丟 `DataError`，在 `import_csv` 之前；`71-90` 壞計畫丟 `ValueError`。
- 未實測：真實 ZIP 版面改變。
- 影響：匯錯檔即污染資料。
- 補驗：以真實 ZIP 配合法但對到多成員的計畫樣式實跑（合法參數），可能改列可實跑。

### C2-25 UpdateTest.test_wrong_plan_types_are_logged_before_going_online（pipeline:877）—保留（限定範圍）
- 目的：欄位型別錯的計畫檔先記錄失敗，不上網。
- 分級：低。只在手動設定 `LOTTO_IMPORT_PLAN` 時。
- 靜態證據：`update.py:81-89` 型別檢查；`cli:231-236` 先 `load_plan` 再建 `Fetcher`，`237-251` 記 `failed`。
- 限定：只對年度檔成立。每日來源啟用時 `cli:200-202` 先讀每日頁（不用計畫檔）；原測試以 `setUpModule` 關閉每日來源。
- 未實測：CLI 整段。
- 影響：設定打錯時年度更新失敗。
- 補驗：以真實 NAS 上打錯型別的設定實跑屬合法操作，可改列可實跑。

## 四、NAS 安裝／一鍵故障分支（21）

`install`＝`deploy/nas/install.py`、`pc`＝`deploy/nas/owner_pc.py`、`report`＝`deploy/nas/owner_report.py`。實機證據：[#139](https://github.com/Wen-2027/LOTTO_STUDIO/issues/139)（befb076）只走正常路徑，含回退演練（`install:547-556` 的有前一版分支）與他專案容器 0 變動；**沒有任何由失敗引發的分支**。

### C2-26 InstallTest.test_leftovers_of_an_interrupted_run_are_removed（nas_install:274）—建議移出（核心：不影響其他專案）
- 目的：只刪本專案的一次性容器，不用 `-f`。
- 分級：唯一會 `docker rm` 的地方，屬 A6。
- 靜態證據：`install:271-277`：過濾本專案標籤且 `oneoff=True`、狀態 created／exited／dead；`401` 在套件安裝前呼叫。
- 未實測：有殘留容器的實跑。
- 影響：過濾錯誤會刪到別人的容器。
- 補驗：實機在本專案自然中斷後比對 `docker ps -a`。

### C2-27 InstallTest.test_rollback_of_the_first_version_only_stops_the_updater（nas_install:305）—保留
- 目的：沒安裝就回退要拒絕；只有第一版時回退只停服務。
- 分級：中。不動資料。
- 靜態證據：`install:445-448` 丟「尚未安裝」；`548-551` 無前一版只 `stop updater` 後返回，不改任何檔。
- 未實測：第一版回退。
- 影響：需人工確認服務狀態。
- 補驗：已過首次安裝，實務上難再發生。

### C2-28 InstallTest.test_a_failed_step_stops_and_can_be_repeated（nas_install:314）—保留
- 目的：任一步失敗即停、不切換、重跑可完成、指示是否需回退。
- 分級：中。可能停更需人工，不動已有資料。
- 靜態證據：`install:409-420` 第一個例外就丟出；`422-428` 指示文字；切換是第 6 步（`405`）；`restore_data` 有資料就不動（`363-365`），以 `rename` 放入（`378`）。
- 未實測：各步失敗。
- 影響：升級失敗需人工。失敗的首次還原會留下 `seed-`、`restoring-` 暫存目錄。
- 補驗：下次失敗時保存整段輸出與目錄清單。

### C2-29 InstallTest.test_rollback_after_an_unfinished_installation（nas_install:327）—建議移出（F5）
- 目的：未完成的安裝回退後維持使用中版本。
- 分級：原列中；讀碼發現切換中斷的缺口。
- 靜態證據：`install:537-546` 有待用設定時只重啟現版或停服務，刪待用檔；缺口 `383-386`。
- 未實測：未完成安裝的回退。
- 影響：見 F5。
- 補驗：修正後再評。

### C2-30 InstallTest.test_every_answer_of_due_is_accepted（nas_install:355）—保留（建議改為直接補測）
- 目的：`due` 的每個回傳值，驗證步驟都接受。
- 分級：低。
- 靜態證據：`cli:262-275` 只回 0、3、5、6；`install:511` 接受 `NOTHING_DUE=0、RETRY_USEFUL=3、5、DAILY_USEFUL=6`（`nas_run.py:49`）。集合相符。
- 未實測：各回傳值下的實機驗證。
- 影響：升級誤判失敗而回退。
- 補驗：以解析兩個原始碼的靜態測試即可完整覆蓋、不需任何資料，建議列 C1。

### C2-31 InstallTest.test_problems_after_the_start_are_reported（nas_install:377）—建議移出（核心：隔離與權限）
- 目的：啟動後發現連接埠等違規要停下並說明新版已啟用。
- 分級：這是容器隔離的把關（無連接埠、非 root、唯讀、只掛本資料夾），屬 A5／A6。
- 靜態證據：`install:517-534`；`416-419`、`422-424` 指示。
- 未實測：違規偵測。
- 影響：偵測失效會讓違規容器被當成通過。
- 補驗：實機正常路徑只證明未誤報。

### C2-32 AutoTest.test_a_damaged_daily_file_is_named_with_the_way_out（nas_install:789）—保留
- 目的：每日檔損壞時指出要搬哪一個檔。
- 分級：中。只影響訊息。
- 靜態證據：`install:497-504` 正則只取 `daily/draws_[LP].csv:` 開頭的行；`changed:` 行不匹配；其他錯誤原樣丟出。
- 未實測：實際損壞。注意：實際損壞時新舊版驗證都會失敗，`go_back`（`610-632`）會**停掉更新服務**，原測試只讓新版失敗；錯誤只保留末 8 行（`161`），多行錯誤可能切掉提示。
- 影響：停更直到人工搬檔。
- 補驗：實際發生時保存整段輸出。

### C2-33 AutoTest.test_labels_that_begin_with_task（nas_install:814）—保留（限定：實機未驗）
- 目的：`Task ID`／`Task name` 標籤下只讀自己那一段。
- 分級：低。只影響報告的監看欄。
- 靜態證據：`install:683-686` 名稱比對允許 `Task ` 前綴，切到下一個 `ID:`／`Name:` 為止。
- 未實測：實機 DSM 輸出。#139 舊版回 `no_task`，修正未部署。
- 影響：監看欄不能當證據。
- 補驗：下次部署 089720a 之後版本的一鍵報告「監看」行，由 Owner 送出、L-A07 核。

### C2-34 AutoTest.test_other_answers_of_dsm（nas_install:822）—保留（限定同 C2-33）
- 目的：DSM 任何怪回應只變成固定詞，不抄內容。
- 分級：低。
- 靜態證據：`install:679-682` → `no_answer`；`683-685` → `no_task`；`689-705` 時間與結束碼讀不出 → `bad_format`；`707-719` 只回 `same`／`other`／`unread` 與數字；`report:112-119` 再過濾。`no_task` 的安全行為有 #139 實機一例。
- 未實測：其他格式。
- 影響：監看欄空缺。
- 補驗：同 C2-33。

### C2-35 AutoTest.test_an_answer_nobody_expected_is_a_failure_too（nas_install:906）—建議移出（核心：同自動回退）
- 目的：非預期回應一律算失敗並回退；舊版也如此就停服務。
- 分級：與分級表列 A1 的 `goes_back_by_itself` 是同一保證（未驗證的版本不得繼續寫資料）。
- 靜態證據：`install:564-567` 任何例外轉 `Stop`；`577-580` 回退；`622-632` 停服務。
- 未實測：全部。
- 影響：失效即以未驗證版本運行。
- 補驗：實際發生時保存 `LS-RESULT` 與輸出。

### C2-36 AutoTest.test_failed_drill_ends_on_the_old_version（nas_install:920）—建議移出（核心：同上）
- 目的：演練失敗回到原版本。
- 分級：同 C2-35。
- 靜態證據：`install:575-580`、`605-608`、`610-621`（目前版本摘要等於目標且有前一版即回退並驗證）。
- 未實測：演練失敗。#139 只有演練成功。
- 影響：停在新版而報告為已回退。
- 補驗：實際失敗時保存輸出與 `current` 連結。

### C2-37 AutoTest.test_the_drill_is_compared_as_a_whole（nas_install:942）—建議移出（核心：不影響其他專案）
- 目的：整段升級加演練的他專案容器比對。
- 分級：A6。
- 靜態證據：`install:591` 開頭記錄；`608` 整段比對；`430-442` 消失或中斷即失敗，新增只計數。
- 未實測：異動偵測（#139 是 0 變動）。
- 影響：傷到別的專案而未回報。
- 補驗：實機 `others` 三個數字。

### C2-38 AutoTest.test_failed_rollback_stops_the_updater_and_says_so（nas_install:959）—建議移出（核心：同上）
- 目的：回退也失敗就停服務；停不掉要明講。
- 分級：停用未驗證版本的最後防線。
- 靜態證據：`install:622-632`：`service=stopped` 或 `unknown`，兩種訊息；不刪資料。
- 未實測：全部。
- 影響：失效即持續更新與發布。
- 補驗：實際發生時比對 `docker ps`。

### C2-39 AutoTest.test_an_interrupted_upgrade_is_repaired（nas_install:969）—保留
- 目的：已是目標版本但驗證不過時重新安裝。
- 分級：中。
- 靜態證據：`install:593-603`：摘要相同且無待用設定先 `verify`，任何例外改走 `install`；之後仍要通過完整驗證。
- 未實測：中斷後修復。
- 影響：需人工。
- 補驗：實際中斷後的下一份報告。

### C2-40 AutoTest.test_failed_sending_or_collecting_keeps_the_new_version（nas_install:976）—保留
- 目的：發布或收集失敗不回退已驗證的新版。
- 分級：低。
- 靜態證據：`install:581-582` 在回退用的 `try` 之外；`559-567` 步驟記 `fail`；`583-584` 仍印結果。
- 未實測：發布失敗。
- 影響：雲端晚一輪。
- 補驗：實際失敗的報告。

### C2-41 AutoTest.test_a_lost_connection_does_not_end_it（nas_install:987）—保留
- 目的：SSH 斷線不讓升級做一半。
- 分級：中。
- 靜態證據：`install:96-113` 吞掉寫出錯誤；`773-774` 只在 `auto` 套用；子程序輸出走管線不受影響（`154-156`）。
- 未實測：真實斷線；斷線是否另送訊號終止行程，靜態無法判定。標準錯誤未包裝，只在收尾時使用（`780`）。
- 影響：可能停在半途，重貼可修（C2-39）。
- 補驗：實際斷線後保存下一份報告。

### C2-42 RunTest.test_each_failure_before_the_nas_stops_there（nas_one_key:223）—建議移出（核心：權限與版本把關）
- 目的：權杖、金鑰、私人庫、程式摘要任一不對就不連 NAS。
- 分級：依分級表自己的 `not_private=A5`、`changed_code=A5`。
- 靜態證據：`pc:471-491`（打包含摘要檢查、密碼、權杖金鑰）、`510-525`（格式、私人）；`pc:651-676` 的 `run` 先 `start` 成功才 `nas`。
- 未實測：各種拒絕。
- 影響：錯權杖或公開庫被接受。
- 補驗：以實際簽發權杖與 Owner 實際庫可實跑成功路徑；拒絕路徑中屬合法參數者可實跑。

### C2-43 RunTest.test_failures_on_the_nas_end_it（nas_one_key:261）—保留
- 目的：NAS 端失敗時報告標失敗、後續步驟不做。
- 分級：低。
- 靜態證據：`pc:534-586`：結束碼非 0 丟 `Stop`，`compare` 不執行；`report:80-95` 只印固定詞。
- 未實測：NAS 失敗下的報告。
- 影響：訊息不清。
- 補驗：下次失敗的送出報告。

### C2-44 RunTest.test_failures_after_the_nas（nas_one_key:275）—建議移出（核心：傳輸完整性與不外傳）
- 目的：私人庫多出檔案、資料包缺或壞、內容不同都要失敗。
- 分級：唯一核對「送出去的就是 NAS 的資料、庫裡沒有別的檔」的地方，屬 A5。
- 靜態證據：`pc:395-406` 多出檔案即停；`588-629` 解不開或 SHA-256 不同即停，只有相同才寫 `compared.json`。
- 未實測：各失敗（#139 只有相符）。
- 影響：外傳或錯包未被發現。
- 補驗：以真實資料包改位元組可做解包失敗的竄改測試。

### C2-45 ReportTest.test_the_longest_report_fits_into_the_address（nas_one_key:338）—保留
- 目的：最長報告放得進網址；放不下改用剪貼簿。
- 分級：低。
- 靜態證據：`report:131-138` 超過 `MAX_URL=2000` 換固定短文；`pc:640-648` 檔案一定先存。可靜態估長：各欄列數固定（更新 4、問題 8、備份 3）。
- 未實測：瀏覽器實際開啟最長報告。
- 影響：需手動貼上。
- 補驗：#139 只證明實際長度可送出。

### C2-46 ReportTest.test_why_the_task_of_dsm_was_not_read（nas_one_key:351）—保留
- 目的：監看欄讀不到時印原因詞，亂值印 `?`。
- 分級：低。
- 靜態證據：`report:35-36` 詞表；`46-47`、`112-119`。#139 實機出現 `監看 no_task`、`監看指令=讀不到 監看重跑=1`。
- 未實測：`no_answer`、`bad_format`、`不符` 與亂值。
- 影響：可忽略。
- 補驗：下次一鍵報告。
