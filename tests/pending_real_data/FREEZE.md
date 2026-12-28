# 產品檔凍結清單（D-089）

下列產品檔的部分防護目前未驗。`tools/check_repo.py` 比對 SHA-256，不符或遺失即失敗。
更新一列雜湊時，理由欄必須改寫成本次變更的理由，並經獨立稽核。雜湊相符只表示沒有改動，不表示已驗證。

| 檔案 | SHA-256 | 理由 |
|---|---|---|
| deploy/nas/compose.yml | 10a979b6179f4acd88caee7de17c74d704eb249c82c9e50f69c32c77b158e7b3 | 凍結於 D-089：data_github_store 等 5 組檢查待驗；D-097：傳入部署庫兩項設定 |
| deploy/nas/install.py | 85f058a3640c6878df7e8d9f11dc0693267aef9752428526bc5bd2ce0fbfc4e6 | T-146：deploy-on 一律拒絕並說明原因，不詢問秘密、不改設定；publish-off 不變；移除只供 deploy-on 的庫名比對。以本機真實設定檔實跑拒絕與 publish-off（compose 缺席）；ssh、sudo 與 NAS 實機未驗；nas_install 等 3 組檢查仍待驗。原理由：T-125：publish-on／deploy-on 提問時輸入結束或中斷改為停止訊息，不顯示追蹤訊息、設定不變。只以本機虛擬終端機實跑 publish-on 的第一、二題（Ctrl+D、Ctrl+C；需 root，非 root 環境略過）；第三題與 deploy-on 僅靜態核證，ssh、sudo 與 NAS 實機未驗；nas_install 等 3 組檢查仍待驗。原理由：T-59 C2 F5：切換時改為複製舊設定到 previous，使用中設定不再移走。僅靜態核證；nas_install 等 3 組檢查仍待驗，未在實機驗過；D-097：deploy-on，publish-off 一併清除部署設定；deploy-on 拒絕資料庫與公開庫（L-A07 P3） |
| deploy/nas/nas_run.py | 955cb51fe2dd8cdedcc413fa65c186b7c33e2be2056fd0f3a5b48a13be42221e | T-154：`run_daily` 的 due 檢查逾時只記錄、不讀每日頁，照常進行發布。以空目錄實跑真實逾時到發布前的權杖檢查；真實傳輸與實機未驗，nas_install 等 3 組檢查仍待驗。原理由：T-31：每日頁沒有應讀期別的喚醒也補送未送出的資料包（先前只在隔日 00:30 再送）。已用空目錄實跑到發布前的權杖檢查；真實傳輸與實機未驗。原理由：T-31：漏讀期別在下一期前補讀、分期計次；`--daily` 手動入口。原理由：T-59 C2 F2：due 檢查逾時視為檢查失敗（照常更新、不加重試）。只驗逾時回傳值；nas_install 等 3 組檢查仍待驗，未在實機驗過 |
| deploy/nas/owner_pc.py | a6f2954e5e5c87a6dba2e7392ce25831b8505e8695671df24ce5b83c55e548e3 | T-107：提問時輸入結束或中斷改為停止訊息，`run` 照常寫出報告。只以關閉的輸入實跑 `check-store` 與 `run` 的第一題；其餘三題僅靜態核證，Ctrl+C 與 Windows 未驗。原理由：凍結於 D-089：nas_install 等 3 組檢查待驗 |
| deploy/nas/owner_report.py | 166e3710337ca4d332f5a8772fcfff2e330ff37dbfbfb77b457e7d4ff454bdfa | 凍結於 D-089：nas_install 等 3 組檢查待驗 |
| scripts/acceptance_checks.py | 9ac9e4ef6b62c7b33c94e17f233353ac0f04967253630cc628064261b5a8b810 | T-59：random_control 改用精確組合分布的 99.9% 區間，移除模擬（D-089、SPEC 6.2/6.3）。data_acceptance 檢查仍待驗，真實資料未核證 |
| scripts/data_cli.py | bbb5e7f2295e51e6d9d4840201ee6b74357c57925506287be18dcbc85356f53a | T-146：publish --github 不再寫部署庫，舊版留下的部署設定只印出提示、照常送加密資料包。以空目錄與空權杖實跑到提示，餘靜態核證；真實傳輸未驗；data_acceptance 等 6 組檢查仍待驗。原理由：T-31：有年度檔抓不到時紀錄為 failed、結束碼 4。僅靜態核證。原理由：T-59 C2 F3：手動 probe、index、years 受停讀紀錄約束並記錄拒絕。data_acceptance 等 6 組檢查仍待驗，實際拒絕情境未核證；D-097：publish 另寫 APP 私人部署庫 |
| scripts/owner_acceptance.py | 687aa5e91044fc205a1d92487c5f833f3c3c04303edcc53fb2a49ebadc6c18d1 | T-59：回測基準改呼叫 exact_baseline，報告欄位 simulation 改為 baseline（D-089）。data_acceptance 檢查仍待驗，真實資料未核證 |
| src/lotto_studio/backtest/__init__.py | 146119f0272c993cc79bce7804b13e36eb2160e83519e3122bd237e8bddb13b0 | T-59：匯出改為精確基準介面，移除模擬介面（D-089）。backtest_walk 檢查仍待驗 |
| src/lotto_studio/backtest/baseline.py | 4f61e4ccf37496896d0761c28f61f85fc44c9c73e5ed532211604d1a521ec5a3 | T-102：exact_baseline、compare 拆出只吃彙總計數的 period_groups、grouped_baseline、grouped_checks，供全歷史回測工具接續；公式未改。僅靜態核證：拆分前後在真實走步結果上是否相同未驗。原理由：T-59：抽樣模擬開獎位置改為精確組合計算（D-089、SPEC 6.2）。backtest_walk、ui_backtest 檢查仍待驗，原檔須改寫介面才能執行 |
| src/lotto_studio/backtest/walk.py | 2816100e61ae62d441cc6055c9bdd60ce339d60fa8b60f0e8662a09f73b0aaf3 | T-31（L-A00 8121516002）：previous_from 由回測自身決定，不接受於設定。原理由：凍結於 D-089：backtest_walk 等 3 組檢查待驗 |
| src/lotto_studio/data/archive.py | eabc71cdb50f4760b8b4f4fc384c74e33feb07cb9ddd503e93b109d1c1ea18de | 凍結於 D-089：data_official_format 等 2 組檢查待驗 |
| src/lotto_studio/data/blobstore.py | 26d330c84fc0b19d5b5ba1d504559abbc17d5d4b2a5287e5f6b489e5b0617558 | 凍結於 D-089：data_bundle 等 2 組檢查待驗 |
| src/lotto_studio/data/bundle.py | 49a66db155fdabc14c0e30902b17de3aff2b601a2a7e1c7cb250e8525671cb45 | 凍結於 D-089：data_bundle 等 5 組檢查待驗；D-097：部署資料檔（公鑰＋簽章明文）的產生與開啟 |
| src/lotto_studio/data/daily.py | 907f343a4286c0b4578cf98865973a7985cd7752f136aeb6a4d2f55c3a9dd375 | T-31：漏讀期別在下一期前補讀、分期計次；`--daily` 手動入口。原理由：凍結於 D-089：data_bundle 等 4 組檢查待驗 |
| src/lotto_studio/data/download.py | a6f7805180f06f18c82ed84da77598d11f7e7b721de84eab3ee845428be97e17 | T-151：讀 manifest.jsonl 改用 store.read_manifest，讀不了的行回報行號後略過，不再使下載與匯入一直失敗。以產品 save_raw 對只有表頭的空表實寫、截斷後驗讀取與 known_origins；下載迴圈與有效下載紀錄的 read_recorded 未以真實回應實跑。原理由：T-31：單一年度檔不存在（404／410）或非可用 ZIP 時不擋其他年度；拒絕、限流、伺服器與連線錯誤仍整輪停止。只驗分類判定，下載迴圈未以失敗檔實跑。原理由：凍結於 D-089：data_pipeline檢查待驗 |
| src/lotto_studio/data/draws.py | fe034a13fb9ffa0340c24b9ac91b38900658fa355a9c44ae0d33cd453de24be6 | 凍結於 D-089：data_corroboration 等 4 組檢查待驗 |
| src/lotto_studio/data/due.py | a6ffa8fcd82233e600c68380a6be46ac35ae6e8e5a88ea0ef18ba5f82911d3f3 | 凍結於 D-089：data_daily 等 3 組檢查待驗 |
| src/lotto_studio/data/fetch.py | 632af09fe8daff71f4562ef1093452a31d8a55981fbabcd9930e65040fd390d2 | 凍結於 D-089：data_daily 等 3 組檢查待驗 |
| src/lotto_studio/data/githubstore.py | 1ea7ad828f1562824b9cef35f4d586cb3731687e97d2ccf488ba55e464d56e62 | 凍結於 D-089：data_github_store檢查待驗；D-097：寫入端可指定部署庫的檔名；D-101：新增只讀一個部署檔的 GitHubReader（GET） |
| src/lotto_studio/data/index.py | 03eb95b26cf53cfa10dbe573f03cc3433c046308e231b252f62f590cb0e2cfa6 | 凍結於 D-089：data_pipeline檢查待驗 |
| src/lotto_studio/data/layout.py | 4b9b6efd6af7fe3a2de9510004e120ee7c954f01701b6bfee5bf692a7cbb6236 | 凍結於 D-089：data_pipeline檢查待驗 |
| src/lotto_studio/data/lock.py | 466a0340e17e8002c83ee745273eb037ec74c82feb781c5e230c895f6be606d3 | 凍結於 D-089：data_nas檢查待驗 |
| src/lotto_studio/data/provenance.py | e952994968760e208418419e3559c9496feb84400bfde0d2f85154c7ca370bfc | T-151：manifest.jsonl 逐行解碼，截在多位元組字中間只略過該行，不再丟掉全部來源紀錄。只以空表紀錄截斷實跑到略過旗標，有效來源紀錄並存時未以真實紀錄實跑。原理由：凍結於 D-089：data_bundle 等 2 組檢查待驗 |
| src/lotto_studio/data/publish.py | 904f38a2430d072b12ceba739be04d3e815b39bbf0a79f41866b9f67f0468da7 | 凍結於 D-089：data_bundle 等 3 組檢查待驗；D-097：同一批已檢查資料另以簽章明文寫部署庫 |
| src/lotto_studio/data/quality.py | a9c33370e427d0baba18dc7a33cca5616403f32682528011d26348704297035c | 凍結於 D-089：data_bundle 等 7 組檢查待驗 |
| src/lotto_studio/data/reader.py | d1ad9a61da8f88e15a33db0f5c734d5fd18853894fa07c636ce376fa66c0fb28 | 凍結於 D-089：data_github_store 等 2 組檢查待驗 |
| src/lotto_studio/data/robots.py | ce04d27ea86639725597b0f3668929aff8db7d4b9c176ccb0060d20e224757b5 | 凍結於 D-089：data_daily檢查待驗 |
| src/lotto_studio/data/routine.py | 383b24e69bbc82c74beeff8bc359bda6dd8ba0e4c3f224817212c91786c76d30 | 凍結於 D-089：data_daily 等 2 組檢查待驗 |
| src/lotto_studio/data/runs.py | c4ea6180a26b9fc6ff5e3a40b2c9bd6abd8bebe7df93163eec0b3a948361a303 | T-31：每日來源停止狀態隨資料包帶到健康頁（只在停止時寫入）。原理由：凍結於 D-089：data_due 等 2 組檢查待驗 |
| src/lotto_studio/data/schedule.py | 55a0c768de298fc70e56dce008dabf08e45ad133b86751c9099441709490fd31 | 凍結於 D-089：data_corroboration 等 3 組檢查待驗 |
| src/lotto_studio/data/snapshot.py | 151d04cdd34f1314a23e5622fc9c1d172a69f876e6ea32a06111e854baec4cd7 | 凍結於 D-089：data_daily 等 3 組檢查待驗 |
| src/lotto_studio/data/store.py | 6473033e31a41e8e331413ac83dc77d2a49f7eaa43dad7a5b2f37672a8804f9e | T-151：新增 read_manifest（壞行回報行號後略過）；前一筆沒寫到行尾時，save_raw 從新行寫起。以產品 save_raw 對只有表頭的空表實寫、截斷後實跑；有開獎資料的匯入未驗。原理由：凍結於 D-089：data_nas 等 3 組檢查待驗 |
| src/lotto_studio/data/update.py | d3fc4b996ba5ea980596b06abf19bb9f063507223d42c31efecc6ce2188ecdff | T-31：抓不到的年度檔列入 download_failures，其餘照常匯入。僅靜態核證。原理由：T-59 C2 F1：主管機關拒絕後，其後任一步失敗仍寫停讀紀錄；request_hold 改為公開名稱。僅靜態核證；data_due 等 2 組檢查仍待驗 |
| src/lotto_studio/domain/__init__.py | 0b3912fa125d442df6b3b5cba9b95f4a6abdf947ca59f7f5f23a44c949929718 | 凍結於 D-089：engine_concurrency 等 7 組檢查待驗 |
| src/lotto_studio/domain/conditions.py | 95eb66e66c8c4ae9f37e9a5b88ce63a3925dce549c4b490d89cc8a27c0440dab | 凍結於 D-089：engine_concurrency 等 7 組檢查待驗 |
| src/lotto_studio/domain/games.py | e8454157f208e7ff7969cdb75378fe27a215ce85d332362f3b0a76afcea8ccba | 凍結於 D-089：engine_concurrency 等 7 組檢查待驗 |
| src/lotto_studio/domain/models.py | e494497a3ec2b212505abfe3f55e630cdf3d1eece02bb28965a8bf38f59eaaa6 | T-31（L-A00 8121516002）：請求加 previous_from（daily／none）：不以舊期充當上期。原理由：凍結於 D-089：backtest_walk 等 8 組檢查待驗；T-84：請求新增必選／排除號五欄與驗證 |
| src/lotto_studio/domain/prizes.py | 2878433ad416004d00aed2af96bcc88407212d858d525aeaf8e39ba0d7663027 | 凍結於 D-089：backtest_walk 等 4 組檢查待驗 |
| src/lotto_studio/engine/__init__.py | ddd5a6ecfb0af44b7af7f15b4bfa79c9d323afddfea7879231e750d49f56be00 | 凍結於 D-089：engine_concurrency 等 7 組檢查待驗 |
| src/lotto_studio/engine/api.py | c7466cd67f597b4d24f6a2789adee4f5e8c5b74ff1c2c47b533fada94b6492a7 | PR 180 L-A07 P2：set 範圍加覆蓋上界（精確列舉）。原理由：凍結於 D-089：backtest_walk 等 8 組檢查待驗；T-84：必選／排除號、第二區、engine-5、通過數套用 |
| src/lotto_studio/engine/combos.py | 818b53b27b628b2fa765cde2883c171a282c35abf0b907502ce62d17dcc2d2d1 | T-50：iter_blocks 可只產生遮罩（numbers=False），不建號碼欄；遮罩逐列相同（新舊全組合比對）。原理由：凍結於 D-089：engine_concurrency 等 7 組檢查待驗 |
| src/lotto_studio/engine/context.py | cb637dfad498eb7330160a14c61f28fea95a1fd4ebd2b312f54a58dd19342d88 | 凍結於 D-089：engine_concurrency 等 8 組檢查待驗 |
| src/lotto_studio/engine/filters.py | da8d6b10e2af5a074fd97cb8a76c1096d3e6d5cbb4db68b89abf0d104aaac35c | T-50：條件式每次只處理 32,768 列、S05 改用 take；結果不變（大樂透、威力彩全組合新舊比對；歷史型條件未實測）。原理由：凍結於 D-089：engine_concurrency 等 8 組檢查待驗 |
| src/lotto_studio/engine/proofs.py | 8e3d1c564e7d4807dd1b7574b7eff2bbf5346b54d679401ab1041299a86a8c42 | 凍結於 D-089：engine_concurrency 等 7 組檢查待驗；T-84：容量與計數證明計入必選／排除號 |
| src/lotto_studio/engine/relax.py | 58b27a89b6947bf730396ae5e6b18f7ad034b38a0f580e51d77a73c40e94ea67 | 凍結於 D-089：engine_concurrency 等 7 組檢查待驗 |
| src/lotto_studio/engine/sampler.py | b68a97773eaa55d4748a4fbcd0017fd197cb85f2d71ae6bcffa671f30c30ac09 | T-50：快取齊備時建 F 不建號碼欄；_can_hold 號碼聯集足夠即停；相同請求結果不變（新舊比對）。原理由：凍結於 D-089：engine_concurrency 等 7 組檢查待驗；T-84：候選遮罩與覆蓋搜尋；未指定時路徑不變 |
| src/lotto_studio/engine/verify.py | 99f57c692dbc9236217a6d7954d3d55957b1cc227cf4e406f4c1fb911390001c | T-31（L-A00 8121516002）：獨立驗證同步：previous_from=none 時視為缺上期。原理由：凍結於 D-089：engine_concurrency 等 7 組檢查待驗；T-84：獨立複核必選／排除號 |
| src/lotto_studio/stats/__init__.py | 4f4022dc33885db7e5d2f9e4eec1bfa5a82467a07bed374b424acda7abfc6cb6 | 凍結於 D-089：stats_extra 等 2 組檢查待驗 |
| src/lotto_studio/stats/extra.py | d4df9d75f9fa52a0b29137b075f4fa71ab825ea9a172bbc839d329a7c4c3d8f2 | 凍結於 D-089：stats_extra檢查待驗 |
| src/lotto_studio/stats/main.py | 81c8714e0d848b58564c632ab317c4cffae76fa59f25e7c2f31fb98f6eb92f9b | 凍結於 D-089：data_acceptance 等 2 組檢查待驗 |
| src/lotto_studio/ui/analysis.py | 33d2b3a31aaa2e794410bf4db46915833bf1413e048a45a686bf4d10699de958 | 凍結於 D-089：ui_analysis檢查待驗 |
| src/lotto_studio/ui/app.py | 4ba12aaff47f4f2f9506ef4dcf5a67f66a0a209bb2cb70479aecb4aa1fbfd8f3 | T-114：重新連線的舊畫面帶來已不提供的分頁時（例如策略研究關閉），改開第一頁，不再出錯。單元測試已跑；瀏覽器未實測此情形。原理由：T-143：首頁不再宣稱資料自動載入，改為只說明來源並請看各頁資料狀態（有無 Owner 閘皆成立）。只改一行文字，有部署來源時的畫面未實測。原理由：T-90／T-138：觸控與窄視窗下，多選已選項目的移除鈕（14×7）與通知關閉鈕加大到 44px，過長項目換行；只改樣式。單元與介面測試及 Chromium 360px 模擬實測（無開獎資料可及的狀態）；手機實機與有資料畫面未驗。原理由：T-127：只補說明字串（按鈕與上傳元件不得用 w_ 鍵）。原理由：T-89：掛上選號設定的網址帶入（`?cfg=`，首次執行套用、先於本機保存）與設定頁的放入／移除按鈕；其他查詢參數與頁面行為不變。新增單元與介面測試並以 Chromium 實測；手機與雲端網址列同步未驗。必選／排除號與尾數依 L-A00 8148967544 改為勾選才放入（本檔未再改動）。原理由：T-96：「我的購號」、歷史對獎、策略研究的模組改為第一次開啟時才匯入（冷啟動匯入量測；容器量測，不代表雲端）；單元測試只驗首頁不匯入，有資料的分支未實測。原理由：T-86：掛上選擇性的本機保存元件（設定頁顯示開關與清除鈕，頁首顯示保存問題）；預設關閉，其他頁面行為不變。新增單元與介面測試並以 Chromium 實測；手機實機未驗。原理由：D-109：主導覽「歷史對獎」改為「我的購號」，歷史對獎預設關閉、開關保留。原理由：T-35：網址帶 `?probe=passkey` 時只顯示臨時通行密鑰探測頁（L-A00 核可，預設關閉、不載入資料）；觸控裝置的多選清除鈕與說明圖示點擊區加到 44px，版面位置不變，瀏覽器實量。原理由：T-35：底部列的連結維持 44px 點擊區；觸控裝置的單選、勾選／開關、文字欄、滑桿加高到至少 44px，640px 以下底部固定列縮小字級與上方留白；只改樣式，不改邏輯。原理由：T-35：觸控裝置的下拉、數字加減、切換、上傳鈕與展開列放大到至少 44px；只改樣式，不改邏輯。原理由：T-35：直式觸控裝置與 900px 以下改單欄（手機雙欄超出畫面）；只改樣式，瀏覽器實量六頁。原理由：T-83：「策略研究」頁只在 `LOTTO_RESEARCH=1` 時出現，預設行為不變。原理由：T-86：「歷史對獎」頁加「我的購號」區塊；介面測試已跑，有資料的核對分支未實測。原理由：T-84（D-102）第二段：三層介面、策略預設、必選／排除號輸入與顯示；單元與介面測試已跑，有資料的分支未實測。原理由：D-094：私人部署時不掛瀏覽器憑證元件。原理由：凍結於 D-089：ui_app檢查待驗；D-101：自動載入的說明文字 |
| src/lotto_studio/ui/attribution.py | ee504a9ef7dc0f29bc5b2e7d3814000c63b313dfcf2d647c0c9124466ae63147 | T-123：顯名改為每頁一個收合盒，標題常顯提供機關、資料集編號、授權名稱與年度檔適用性未核實；內文不變。有資料的分支未實測。原理由：凍結於 D-089：ui_attribution檢查待驗 |
| src/lotto_studio/ui/backtest_view.py | d8a2cc7c9d004989920b49423e2c484772a7d819953f52c7c13688a08dbcc497 | T-136：命中分布圖把要求期數與判定期數寫進標題與資料列，圖的下載（圖片、資料表）一併帶出；走步與檢定計算不變。僅靜態核證，有資料的畫面與下載未實測。原理由：T-122：注數、亂數種子、判定期數改用 capped_input；T-124：引擎各期狀態改中文。有資料的分支未實測。原理由：T-127：按鈕鍵改名依 T-94 的 `bt_batch`。原理由：T-94：長回測未完成時鎖定設定（改列開始時固定的值），丟棄進度須兩段確認；「執行一批」按鈕的鍵改名，原鍵會被重新指派而使頁面出錯。走步與檢定計算不變；鎖定、捨棄以不含開獎資料的介面測試驗證，由畫面開始新回測與有資料的分支未實測。原理由：L-A07 PR 264 P3：上次選號設定每彩種各記一份（不含開獎資料），換彩種產生號碼不再丟掉長回測進度。原理由：T-83：加長回測（分批接續，固定期間、完成前只顯示進度），短回測的策略與結果組裝抽成共用函式，走步與檢定計算不變；有資料的分支未實測。原理由：L-A00 8147566445：超限期數不再紅字停留並與舊結果並列，改由既有邏輯收回上限。原理由：T-31（L-A00 8121516002）：回測設定排除 previous_from。原理由：T-83：比較組數的累計抽成 count_runs 供多策略比較共用，算法與鍵值不變。原理由：T-84（D-102）第二段：三層介面、策略預設、必選／排除號輸入與顯示；單元與介面測試已跑，有資料的分支未實測。原理由：T-59：頁首加「部分未核證」說明（D-093、L-A00 確認），不改計算。先前改精確基準（D-089）後 ui_backtest 檢查仍待驗，畫面結果表未核證 |
| src/lotto_studio/ui/batch_prize.py | 6cc658e16d544e7691e7364148856905277f8087b98d2e9c07046e9603cbe57e | 凍結於 D-089：ui_batch_prize檢查待驗 |
| src/lotto_studio/ui/batch_view.py | b2a0c17b4efd410d0444876e86ce8e2658b87613f9e1bd3c8aa3c2e60f5169fa | T-122：明細頁次超限收回並說明。有資料的分支未實測。原理由：T-59：頁首加「尚未完成核證」說明（D-093、L-A00 確認），不改比對。ui_batch_prize 檢查待驗 |
| src/lotto_studio/ui/bought.py | 466b68bf7a978f6ec3ee0244223002e746b22dbd6c241e9f21190537dafe2add | T-91（D-089）：test_bought 原檢查停跑；購買標記往返、實際標記與改回、有期別的核對待驗 |
| src/lotto_studio/ui/bought_view.py | 8c689558411a17b6d84837bf1837a1c659f43399bda4ac78b0f14ae397ea48b6 | T-115：JSON 下載鈕下方加連結失效說明；標記與核對不變。單元與介面測試及 Chromium 360px 模擬實測（無開獎資料可及的狀態）；手機實機與有資料畫面未驗。原理由：T-91（D-089）：test_bought 原檢查停跑；購買標記往返、實際標記與改回、有期別的核對待驗 |
| src/lotto_studio/ui/charts.py | 51f9b51779d4f468d00664ae12fb53b4b9a9ed1630b41cdfe72e40c9dc2957b0 | T-136：paired_bars 加必填的涵蓋期數（圖標題與資料欄），高度 220→240 容納標題；僅靜態核證，圖面與下載未實測。原理由：T-104：熱力圖說明註明顏色只表示本圖內的相對高低；只改說明文字，有資料畫面未驗。原理由：凍結於 D-089：ui_analysis檢查待驗 |
| src/lotto_studio/ui/health_view.py | 01f5405eb91800bff1ca27e691ee336478ed03fb8c8340617d94cb5c2272b6a7 | T-143：資料健康頁首行不再宣稱資料自動載入。只改一行文字，有部署來源時的畫面未實測。原理由：T-123：顯名與年度來源檔網址、SHA-256 收在同一收合盒；清單讀取問題與來源註記留在盒外。有資料的分支未實測。原理由：T-124：資料狀態改中文顯示，GAP_UNVERIFIED 依 SPEC 8.2 保留代碼；判定不改。有資料的分支未實測。原理由：D-094：私人部署的說明文字。原理由：T-59：雲端模式加已知缺陷 F4 提示，不改判定。原理由：凍結於 D-089：data_daily 等 4 組檢查待驗；D-101：說明與讀取方式文字；T-31：年度檔失敗與每日來源分開顯示 |
| src/lotto_studio/ui/limits.py | 09079db44f632f323039589be496cc0e9dd8fedf29f9b84a8c1c6359c6a75cc6 | 凍結於 D-089：ui_app檢查待驗 |
| src/lotto_studio/ui/local_data.py | c367eb2299e679d31c65246083080eb05216d9dd09fbeb1772b162a1ef28a73b | T-31（L-A00 8121516002、8121775972）：健康報告加 drawn（開獎時刻已過而未取得的開獎日）。原理由：T-86：健康物件帶出全部未核對的每日暫存列；無資料分支已跑，有資料的分支未實測。原理由：T-31：每日來源停止狀態隨資料包帶到健康頁（只在停止時寫入）。原理由：D-094：加私人部署資料來源（不持有憑證）。原理由：凍結於 D-089：data_daily 等 10 組檢查待驗；D-101：註解 |
| src/lotto_studio/ui/main_stats_view.py | 53be8cddde4c8089e831dea85df580dd6e589ae08c64acf859a2b7874f9d28a9 | T-123：不再自行顯名，改回報顯示了哪個彩種，由頁面統一顯名一次。有資料的分支未實測。原理由：T-31（L-A00 8121516002、8121775972）：統計頁註明截至日與未納入的開獎。原理由：T-83：呼叫 S07／S09 指標區塊（預設關）。原理由：凍結於 D-089：ui_stats_page檢查待驗 |
| src/lotto_studio/ui/messages.py | 4e36f09498512b462feb7fb8b8d45fa945b3d0b73814fc5fcb0b7ed1d723db8f | T-84（D-102）第二段：三層介面、策略預設、必選／排除號輸入與顯示；單元與介面測試已跑，有資料的分支未實測。原理由：凍結於 D-089：ui_app檢查待驗 |
| src/lotto_studio/ui/pages.py | dfd45fd7e1e461f8f2cfe09ddf30e8755752f05234a28f01999e282ede11b95e | T-123：歷史統計頁兩個區塊的顯名併成頁尾一個收合盒。有資料的分支未實測。原理由：T-96：各頁面模組改為第一次開啟時才匯入，策略研究的開關與頁名移到這裡；單元測試只驗首頁不匯入，有資料的分支未實測。原理由：凍結於 D-089：ui_app 等 2 組檢查待驗 |
| src/lotto_studio/ui/panel.py | 4e7d55028b455e7847fccdda199e3b6703d628704e6967cd74bd6cdbcf75e596 | T-142：未繪出或先讀取時，條件參數、自訂期數與注數也以下限為準。以無資料狀態跑介面測試，手機實機未驗。原理由：T-109：注數與條件參數輸入超過上限時收回上限並說明（沿用 capped_input），同一次執行的請求也以上限為準。以無資料狀態跑介面測試，手機實機未驗。原理由：PR 314 稽核（L-A07）P1／P3：佐證年界清單與來源註記移到收合盒外常顯；只有期別序號缺口時不寫「缺 0 期」。僅靜態核證與無資料狀態實跑，有資料的分支未實測。原理由：T-120：策略選號「注數」上方的資料方塊併成一行收合列（資料截止日與期別、缺期數、STALE 等異常與 GAP_UNVERIFIED 標記在收合列，細節展開才看；載入失敗不收合）；資料判定與請求內容不變。僅靜態核證與無資料狀態實跑，有資料的分支未實測。原理由：T-89（PR 288 稽核 P2-1）：注數超過上限時程式自動收回，不視為使用者改設定（不因此覆蓋本機保存的設定）；收回行為本身不變。單元測試與 Chromium 實測；手機實機未驗。原理由：T-31（L-A00 8121516002、8121775972）：資料狀態未知或開獎後尚未取得時，不以舊期充當上期；註明截至日。原理由：T-83：排除尾數與必選號衝突時指出號碼（僅提示）。原理由：T-83：進階層新增「排除尾數」，併入既有排除號（請求欄位與引擎不變）。原理由：T-35：選號摘要分清「策略開啟」與缺資料本次不執行（顯示用，選號邏輯不變）。原理由：PR 181 L-A07 P2／P3：摘要列出設定頁的值與鎖定、停用項。原理由：T-84（D-102）第二段：三層介面、策略預設、必選／排除號輸入與顯示；單元與介面測試已跑，有資料的分支未實測。原理由：T-35：選號頁顯示缺期、每日來源較新一期只顯示、開關取用（號碼不入工作階段狀態）（有資料的分支未實測）。原理由：凍結於 D-089：ui_app檢查待驗；手動上期未滿 6 個時不顯示「使用手動輸入」 |
| src/lotto_studio/ui/prize.py | d496710463d033ee98c02323f228c4e86482f30e77e2050979d572d25abfbd07 | 凍結於 D-089：ui_app 等 2 組檢查待驗 |
| src/lotto_studio/ui/prize_view.py | ca943acfd641b878dede1f7d9be7dc4d0e5e611f8c032710b6d525dae249226e | T-122：頁次超限收回並說明。有紀錄的分支未實測。原理由：凍結於 D-089：ui_app 等 2 組檢查待驗 |
| src/lotto_studio/ui/profile.py | 3c4e8db1356798cb815b721a83c6b308dd407a02b8d0745abd502b86e731c1da | T-84（D-102）第二段：三層介面、策略預設、必選／排除號輸入與顯示；單元與介面測試已跑，有資料的分支未實測。原理由：凍結於 D-089：ui_app檢查待驗 |
| src/lotto_studio/ui/profile_view.py | 9d905bbc8efeb313c997f9b838455acf1315ddfdf6fbbbefcd6898724efd2738 | T-115：設定檔下載鈕下方加連結失效說明；匯出匯入行為不變。單元與介面測試及 Chromium 360px 模擬實測（無開獎資料可及的狀態）；手機實機與有資料畫面未驗。原理由：T-83：匯入與恢復預設時清除尾數選擇。原理由：T-84（D-102）第二段：三層介面、策略預設、必選／排除號輸入與顯示；單元與介面測試已跑，有資料的分支未實測。原理由：凍結於 D-089：ui_app檢查待驗 |
| src/lotto_studio/ui/records.py | 5865b9076ce0ed5cc66aa155e84687c6c1be7119110fe361fba611ab278db106 | T-148：新增 not_held，匯入時略過工作階段已有的相同紀錄（同檔內相同列照筆數保留）；匯出與檢查規則不變。購買標記與上期號碼的比對未實跑。單元與介面測試已跑（紀錄一律由引擎依請求產生）；有資料的畫面與手機未驗。原理由：T-31（L-A00 8121516002）：previous_source 接受 daily。原理由：T-86：紀錄加購買標記（bought、draw_period），不收金額欄；匯出入往返與拒收測試已跑。原理由：T-84（D-102）第二段：三層介面、策略預設、必選／排除號輸入與顯示；單元與介面測試已跑，有資料的分支未實測。原理由：凍結於 D-089：ui_records檢查待驗 |
| src/lotto_studio/ui/records_view.py | 9ece2d2701379359f5c6c575986087846567d815f5a46da0d96a8f7bd1535e9a | T-148：匯入去重並顯示略過筆數；T-149：清除先詢問、可取消。清除確認另以無開獎資料的 Chromium 實測。單元與介面測試已跑（紀錄一律由引擎依請求產生）；有資料的畫面與手機未驗。原理由：T-115：JSON／CSV 下載鈕下方加伺服器重啟後連結失效的說明；下載、清除、匯入行為不變。單元與介面測試及 Chromium 360px 模擬實測（無開獎資料可及的狀態）；手機實機與有資料畫面未驗。原理由：T-124：上期來源 history 顯示為「歷史資料」。有紀錄的分支未實測。原理由：T-86：紀錄說明文字依本機保存開關顯示；清除、匯入、下載行為不變。原理由：D-109：提示文字改指「我的購號」頁。原理由：T-31（L-A00 8121516002）：上期來源顯示每日來源。原理由：T-86：有已購紀錄時顯示待核對提示；上傳處加勿放金額提示；清除與匯入行為不變。原理由：凍結於 D-089：ui_app 等 2 組檢查待驗 |
| src/lotto_studio/ui/remote.js | 41afe129e08acdc893e7605c9e8e0988aa2cf39cb53f42629e8929a8940f0337 | 凍結於 D-089：ui_remote_data檢查待驗 |
| src/lotto_studio/ui/remote.py | 5580876bd8396f297740c2cd7afc800a4991b93a273274eb537675e4413a4d3b | PR 265 稽核 P2：登出時一併刪除本機保存。原理由：T-83：存取結束時一併清除長回測進度 `backtest_batch`（含逐期注與命中，D-081）。原理由：T-35：「尚未設定」狀態加下一步說明（只改文字）。原理由：T-83：存取結束時一併清除研究狀態 `research_state`（含開獎資料，D-081）。原理由：T-35：_drop 說明補記使用者存的紀錄保留（僅註解，L-A07 PR 168 P3）。原理由：T-35（PR #152 稽核 P3-2）：部署設定的秘密檢查擴及 secrets 各區段名稱，並拒絕 GitHub 權杖開頭的值；_drop 註明撤權後保留 backtest_runs。ui_remote_data 檢查仍待驗，前綴規則僅靜態核證 |
| src/lotto_studio/ui/results.py | 0040faecbb00ebb0c05be407ac7b2c51bca0d2a143ac6d79fdcae9c4e5907653 | T-124：結果標題不再附狀態代碼。原理由：T-104：超過 10 注時條件驗證表的「實際值」只列前 10 注並註明總注數，其餘在逐注解釋查看；以引擎候選號碼跑介面測試，手機實機未驗。原理由：T-31（L-A00 8121516002）：上期號碼來源顯示每日來源。原理由：T-84（D-102）第二段：三層介面、策略預設、必選／排除號輸入與顯示；單元與介面測試已跑，有資料的分支未實測。原理由：凍結於 D-089：ui_app檢查待驗；T-85：逐注解釋單注檢視 |
| src/lotto_studio/ui/selection.py | 871835391d59f98b7659a7dfe4d8e4a3555cf3eb7d9d5ac75abc815966044e22 | T-121：換彩種後不顯示另一彩種的上一次結果（只提示一行，切回再顯示；紀錄不動），顯名只隨目前彩種；無資料狀態以引擎候選號碼跑介面測試，有資料的分支未實測。原理由：T-96：回測頁模組改為第一次按「產生號碼」時才匯入；行為不變，有資料的分支未實測。原理由：L-A07 PR 264 P3：產生號碼後把設定（不含開獎資料）交給回測頁按彩種保存。原理由：T-35：選號摘要分清「策略開啟」與缺資料本次不執行（顯示用，選號邏輯不變）。原理由：T-84（D-102）第二段：三層介面、策略預設、必選／排除號輸入與顯示；單元與介面測試已跑，有資料的分支未實測。原理由：凍結於 D-089：ui_app 等 2 組檢查待驗 |
| src/lotto_studio/ui/stats_view.py | ca2e94b7b3eefa00ec8b063ba3dc6006c602e1cfe9ff4dc1a349989071fd3e9c | T-123：不再自行顯名，改回報顯示了哪些彩種，由頁面統一顯名一次。有資料的分支未實測。原理由：T-122：統計參數超限收回並說明。有資料的分支未實測。原理由：凍結於 D-089：ui_stats 等 2 組檢查待驗 |
| src/lotto_studio/ui/texts.py | 752134d21222e7d15b653e98008e721406604c8a3b7aba8e5e41afd77852dba7 | T-159：新增研究進度檔下載連結失效的說明字串。單元與介面測試已跑（紀錄一律由引擎依請求產生）；有資料的畫面與手機未驗。原理由：T-115：新增下載連結失效的說明字串。單元與介面測試及 Chromium 360px 模擬實測（無開獎資料可及的狀態）；手機實機與有資料畫面未驗。原理由：T-124：跨年接合說明的標記加中文「期間未確認」，保留 GAP_UNVERIFIED。原理由：D-109：未設定資料來源的提示改指「我的購號」頁。原理由：T-84（D-102）第二段：三層介面、策略預設、必選／排除號輸入與顯示；單元與介面測試已跑，有資料的分支未實測。原理由：T-35（D-087）：只改 USER_INPUT 一個字串為「使用者輸入、未驗證」；原凍結原因（ui_app 等 2 組檢查待驗）不變 |
| src/lotto_studio/ui/widgets.py | 3c2a1ca66f1fe7dd00badc3e89e1453c60dc150164cdad344120db34d0dfe0ce | T-114：新工作階段收到舊畫面的控制項值時採用該值，不再先寫預設值蓋掉；選號設定（含單選、清單、滑桿）在畫出前就讀回，切分頁不遺漏（PR 334 稽核 P2）。用到 Streamlit 1.69.0 的內部介面。單元測試與 Chromium 實測（無資料狀態）；手機與雲端未驗。原理由：T-142：capped_input 低於下限時收回下限並說明；數字欄不設 min_value（否則瀏覽器只顯示紅字、不送出）。以無資料狀態跑介面測試與 Chrome 實測注數欄，有資料的分支與手機未實測。原理由：T-122：加 capped_input，超過上限的數字收回並說明；元件行為以參數跑介面測試，有資料的分支未實測。原理由：凍結於 D-089：ui_app檢查待驗 |
| streamlit_app.py | ac4ab35dd6465c656327121e551ea1a43ccb535da042a5500f94b3f377463464 | 凍結於 D-089：ui_app檢查待驗 |
| tests/pending_real_data/frozen_test_backtest_walk.py | 135f1a0191bc9b70f43cf20a842b79d5505f1eb302d28c1bfcc1b80ec62b9cd1 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_data_acceptance.py | 237b9fe8ee40fae0add5c3a857f2e04b05ccd795bf46eadf5d02053263705c9d | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_data_bundle.py | d04030f2c43233a165541b099d79c4c25bafd8c483ffc7d392f42300ff90ebb5 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_data_corroboration.py | 8865d649bba2d3a4c10c99e503f5f1322386c9e98002b2b67b050637a5e00ae4 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_data_daily.py | 02d14b392ebff66d598c2f54eacfbf5077379593596db059d44c5321edc5c63e | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_data_due.py | 6b5ac87055ea9ad70b3cec6eb52d73b7579805b4d0c10ef8d699c31833c15e1d | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_data_github_store.py | cca5df310483bfae2305773d12875956d26bbed9961a82bb621485e2bd623f2d | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_data_nas.py | b8cd2eef4bfcd17bff88a51757b385fd4d97ae98e10d1fbc23bca42b8d5e885b | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_data_official_format.py | 69d293ebd2cefbb19a5584914aae46446ba4beb0da25b0811721a6ce9dbb5143 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_data_pipeline.py | 6f023db3c014dddd554702eff30dc4af039bce446632a51a63f496a4d46a92ef | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_engine_concurrency.py | 837e822c1eee3747ac17c8064054537a02401d66c3f49c36c6ca434128b85b31 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_engine_contract.py | 150c4ef55aa500930dc5428848357465860deaa016592fc42bfec078ae6a954a | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_engine_counts.py | ea234c9b0a1273b82bfd9d40edf7839c503c642195605cae23f4102a821fb618 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_engine_golden.py | 3eaab6f5626b689b2721a4e4db4e8c9e11b88804f71dfbe169da499ef587cbf8 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_engine_prizes.py | 0e733d5d7ae86c73bef251cbf9d60b471c39f820c9f87cb887cb95ef96bf8227 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_engine_properties.py | 30b44dde9dcfb8072d959e1ecf0c180f0c74215516ac8d0db5afea961a7f803b | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_engine_shared_bitmaps.py | 0ab825bd17f102a8417b9675d68b0b4c40614145c25d06d3daa01da37f6826ff | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_engine_solving.py | b4d88f48917fd279ce23cf7b78bc148c46463fd1d6b3237d41b8bd1223c923c8 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_engine_support.py | 0a72f90fba012a080657f1b207715bf88f0c5fe19b1c4eb64c8c9fec884b4b63 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_nas_install.py | 03fc1129f5ceb859d2034286a6203690ac3ca886b30694cf81dc379bcf6b4f9d | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_nas_one_key.py | 3c96cf76ddd7f96166a8da59db8fa3b9d4e6c15f797587cee5e66e82f9f7c1a4 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_nas_owner_pc.py | 70db0be6d14bc7d50f08d06cca783870cc1ae252385ddddfd1040e9ea1430024 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_stats_extra.py | e3537fc7fc7506e0d6dab8d81a5e5a7437dc689ce8f116b14d4ffdbc076470ed | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_stats_main.py | c30ab762c5fd4db28299a168420227a5047c58e156ee614a0efd1b669bc78b78 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_analysis.py | 848666d81befd56e7aec21eac09e81b009b279e052ab6277f715f4c922b2e97d | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_app.py | 7386959905838caf78e1d2ca664313efeccf37e3aa712b0a5c09885d3ad50f59 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_attribution.py | a3aeb9c172ff80ddc3494f1d39e5f33658ca6593aae95fb44e4b0fd017e139fa | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_backtest.py | 4cf3d30a707831179d6aebeeff3eee1f7ebc024714ac27fbcff59ade9308d5bd | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_batch_prize.py | 545447ce14141879e23cb7efe8b5baf4f1f00f3d89903cae9deed22dd2fcc1a4 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_corroborated.py | e4c85de2ee9cfcf10d0b11ec01dd19fed37ecf4081e23aaff0d8c451494f14af | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_health.py | 6ded48ed52cba7277b6a7b469a9d482eb20475565dc50307836e1e8f47b13a1f | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_local_data.py | ae639017cbf453107ae7aea8e94c4c1832a67f431c3bf6ba1d65ca920945f6f9 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_prize.py | 020b03ab7eb8b2ad759dbe55c65d8a27c6925419e09fd87cac2ca7b6810d9542 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_records.py | b0178e10964ee8b8e4f5391ebaf8dc3c72a6b37c023a987750128c6740d27107 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_remote_data.py | bb8160f8ddfd6b7afb2543610b8f9a58c0b90b4c58d26b2d7b48987b05f337b7 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_stats.py | 23622efc9d284e1f13de03371f3e1783bbbbba4a846d5a11db86fa85f2832141 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_stats_page.py | e503a81af18b294ce9e5213db3e4d1a5a18212c69e2347cc3126ad885abe80c7 | 原檢查原文，不得改動或刪除 |
| tests/pending_real_data/frozen_test_ui_update_overview.py | 2db020d6f50b87b6aaff67491fb21629a235b9322ffa48ffd0dff0a56d492367 | 原檢查原文，不得改動或刪除 |
| tools/check_repo.py | dd65fe3e3aeff36e1a71399440f47412fd7b51a3aa9a0f809e08e10e8fc2eab0 | T-133：清冊標為「同一檢查原樣」且以 `→` 指名的項目也比對函式本體（docstring 不算；檔內共用函式與常數不比）；其他檢查不變。原理由：T-119：清冊 README 的分檔列、分範圍合計與「未驗」合計逐項核對 CHECKS_*.md，認不得的清冊小標即失敗；其他檢查不變。只核對件數，清冊分類本身是否正確仍靠稽核。原理由：T-110：已追蹤檔案行首殘留 git 合併衝突標記即失敗（單獨的 ======= 不算）；T-113：CHECKPOINT 恰好一對標記行時，產生區塊才不計行數；其他檢查不變。原理由：T-99：統計行加可領 READY（分施工線）、待審、已過閘未併、退修；其他檢查不變。原理由：CHECKPOINT 行數上限不計 status.py 產生區塊（其列數隨租約與 PR 增減）。原理由：D-107：移除固定 3 租約上限，只擋同一任務重複。原理由：T-86：允許清單加入本機保存元件 `ui/device_store.js`（只讀寫一個 localStorage 鍵）；其他檢查邏輯不變。原理由：T-35：允許清單加入臨時探測頁的 `ui/passkey_probe.js`，可隨探測頁移除；其他檢查邏輯不變。原理由：凍結於 D-089 第二輪：閘門、任務紀錄與租約檢查大多停跑；本次同時修改：清冊支援第二份保存檔 frozen_g8_ |
| tools/status.py | 17802a70ad8d47dea5a2921112c445f7d86308e929fe849dd2777dbe7fa8c74f | T-131：開啟中 PR 的標題提到而不計的任務號印一行提示；任務號認定、稽核結論、合併與推送不變。提示的印出（需 GitHub 回應）未實跑，只以真實提交標題測提示文字。原理由：T-117：任務號只認標題宣告施工處（開頭清單後接冒號或「整合併入」後的清單、標題結尾括號內的完整項目），只提到者不算，未宣告時看分支名（標題含範圍則不看）。稽核結論、合併與推送的未驗項照舊。原理由：T-99：開啟中任務列的狀態欄依租約與 PR 改寫、可回復，產生區記原值與已併入紀錄。T-103：PASS 只認擁有者帳號經 claude app 且寫明 head SHA 的首行（無法分辨稽核者與施工者）。稽核結論、合併與推送的未驗項照舊。原理由：依 L-A00 8119969729（現行）：裁示讀取僅列出，狀態同步不停；--merge 僅在 Issue 讀不完整或未回覆裁示明示停併時拒絕。原理由：加 --rulings，完整分頁讀 Issue #1、只認 [L-A04][ACK 開頭的回覆（PR 234；其「任何未回覆即停」已被上句取代）。原理由：凍結於 D-089 第二輪：稽核結論與狀態推送檢查大多停跑 |
| src/lotto_studio/__init__.py | 156f551ca72afc1902adc686ba021d5b5bfe193db19de594b3311e9f71e56fd1 | 凍結於 D-089 第二輪：配置器失敗分支檢查停跑 |
| src/lotto_studio/ui/pass_ratio.py | fb310e501b7258afd8c4ed51508053d95abc5fb73672f9b8c382934cd2e5f4f2 | T-155：表下寫明各列是否套用必選號與排除號（已對引擎精確組合核對）；計算不變。單元與介面測試已跑（紀錄一律由引擎依請求產生）；有資料的畫面與手機未驗。原理由：T-124：錯誤標題不再附狀態代碼。原理由：T-84（D-102）第二段：三層介面、策略預設、必選／排除號輸入與顯示；單元與介面測試已跑，有資料的分支未實測。原理由：凍結於 D-089：撤權清除的快取鍵格式檢查待驗（L-A07 PR 146 P2）；第二輪失敗訊息檢查停跑 |
| src/lotto_studio/ui/upload_guard.py | 9e02d0944fe2092478cd5f19900e54670362111b5279b4ab141907683fc4e25d | 凍結於 D-089 第二輪：上傳總量檢查全部停跑 |
| tests/pending_real_data/frozen_g8_test_backtest_walk.py | 10d50d42bf050e6bac7de88b224a3d58a1f7d54907f33954f15dc7572f20aa15 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_g8_test_data_acceptance.py | fd2706209329f22ba1a88262be8983686b3e6eb49eb362d16272976992374fe3 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_g8_test_data_bundle.py | 307b84bd527f46b3f5e39763ceeceec9f2311e3e7d30fdbf97e4702e77fc7a2f | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_g8_test_data_daily.py | 43af60159eca685d752254c10f063c2a4ee3ce9eaee6ab5e857cf204e6397e81 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_g8_test_data_due.py | 41b6db6fc748c13be1bc2799d0e62da7725d53ddaa464960e062ef2336d2b064 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_g8_test_data_official_format.py | ccb6ae66ae7055e2752668ad513d0b88871b4ea133727928b2b9d89b89e073c4 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_g8_test_data_pipeline.py | 39be35b1f9bd96f9d7ee5d0e7b304d3a54b8910d379f76b791ed98ce78d9dfd7 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_g8_test_ui_analysis.py | 55f78c756b5c7fff4d958945f3b5c29cd2716e26f8d0a3bd35b3500e6ca710bc | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_g8_test_ui_batch_prize.py | 34d77a7ed7412b2aaf9275da514f0251f50f89cecee7cf580f7572be1483bb52 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_g8_test_ui_local_data.py | 681fb750f054ef1c90b5c9a4214cafa116b1599cb5631687674273fda7201be6 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_g8_test_ui_remote_data.py | 16935504547d187a2d02f768cc69be46e6b8822cd5fa07598e13812dd9daf28f | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_g8_test_ui_update_overview.py | f8850313c79b1594834d589f566fe2f76d8ef34bd4f57a3cdb9d37a11fe36092 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_test_bought.py | 2455eb137a125717407d5899d4a513f0860b0689d1b7025df63cc3909d381c5e | 原檢查原文，不得改動或刪除（T-91） |
| tests/pending_real_data/frozen_test_check_repo.py | 650b17833c350acb3b6a3c75c73c823917b064af62df5ff19f1c109c1a9c386c | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_test_engine_memory.py | 37a824c52c30111b3325f60b2fa56c6e5bb88e905ef58ab6d316a8a70059daa8 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_test_nas_check_store.py | 799e70a08eadd4bc08a7e498e1b4b30647ef2c7d9b56cc807b6442fbac09a329 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_test_status.py | 0a00565145ecb7f2828dd78d158676e9faca11efc68b033b67fcd44a1bcecd1c | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_test_ui_beta.py | c082e925e5a756fd621430a413e91b74460cf5035871213fa46082c3054d355c | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_test_ui_pass_ratio.py | d24c95317c0dea2ce1b67fcb04656de63349a9373a63e57883d18665af5d25d7 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_test_ui_profile.py | ed8c1a09074874d2396e1be3c2a064d5334ba4c5a39f7058f28739acff2ecdf1 | 第二輪保存原檔（D-089）：停止執行前的版本 |
| tests/pending_real_data/frozen_test_ui_upload_guard.py | ee9389fb0c2761271a8aaa9bb94cd9485d1f65b4b0f6cbf374e833b1d0870677 | 第二輪保存原檔（D-089）：停止執行前的版本 |
