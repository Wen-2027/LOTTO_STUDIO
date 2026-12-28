# 未驗檢查分組（D-089）

T-112 重算（待 L-A07 核證）：E1、E2 兩列依 [CHECKS_engine](CHECKS_engine.md) 逐類別重計。第一欄含指名替代（清冊以 `→` 標示；T-92，L-A07 於 PR 293 判定可接受），括號內為其中的指名替代件數，其餘為原樣執行。相對 T-92 前（E1 37／16／14、E2 5／13／20）：指名替代加 16（E1 3、E2 13），另 E2 有 2 項 LimitTest 由縮減改列原樣。

engine_shared_bitmaps、engine_solving 按測試類別分屬兩組：E1 為 SameResponseTest、ProofTest、RelaxTest、LeastRelaxedStageTest、VerifierTest；E2 為 SharedCacheTest、ProcessCacheTest、LimitTest、StepAsideTest、LockWaitTest、MemoryTest、RefineCapTest、RefineSpeedTest。這是按整個類別劃分時，唯一能重現 T-92 前兩列件數的分法。

每組一列，按「檢查目的＋共用依賴」。不逐項開任務。件數含第一輪原檔、第一輪新增檢查與第二輪新保存的原檔；逐項清單見 CHECKS_*.md。「能否無資料完成」指不取得任何開獎資料時能做到的程度；完成仍須 A07 核證。

| 組 | 檢查目的 | 共用依賴 | 原樣執行／縮減／未執行 | 需要的真實資料或物件 | 核證方式 | 負責 | 能否無資料完成 | 原檔 |
|---|---|---|---|---|---|---|---|---|
| E1 | 選號硬性條件、跨組零重疊、放寬與鎖定、證明與獨立覆核 | engine、domain、verify | 40（指名替代 3）／15／12 | 真實歷史區段與上一期號碼（S01、S06、S07、S13、S14 必需） | 擁有者私人電腦或 NAS 以真實資料跑同一性質並用 verify_tickets 覆核；不需歷史的部分用整個組合空間的精確比對與靜態核證 | A05（資料 A02） | 部分：不需歷史的條件可以；歷史條件不可 | engine_contract、engine_counts、engine_golden、engine_properties、engine_shared_bitmaps、engine_solving |
| E2 | 時間／節點上限、鎖讓渡、快取上限、併發與記憶體分支 | engine.api、sampler 的常數與鎖 | 20（指名替代 13）／6／12 | 正式常數下實際觸發的案例；歷史條件另需真實資料 | 以合法參數與真實鎖、真實時鐘實際執行；需改常數或注入例外才到得了的分支做靜態核證，否則維持未驗 | A05 | 部分 | engine_concurrency、engine_memory、engine_shared_bitmaps、engine_solving |
| G | 級距表分期、逐期與批次對獎、未核實期別、缺號不猜 | domain.prizes、ui.prize、ui.batch_prize | 1／10／21 | 真實開獎號碼與期別（合法取得、可追溯）；官方獎級文件 | 級距與組合數用精確數學；對獎以真實期別在擁有者私人電腦逐注人工或另一程式重算 | A03、A06 | 部分：級距表可以；對獎結果不可 | engine_prizes、g8_ui_batch_prize、ui_batch_prize、ui_corroborated、ui_prize |
| B | 回測不偷看未來、分期評分、隨機對照與檢定 | backtest.walk、baseline、engine | 3／6／22 | 足夠期數的真實歷史區段 | walk.py 結構靜態核證（已有，非執行期證明）；擁有者端以真實資料跑 recheck 與重複比對；機率用精確組合 | A03 | 部分：僅結構與機率 | backwalk、g8_backwalk、ui_backtest |
| S | 第一區與特別號／第二區統計、顯示與拒絕 | stats、ui.stats_view | 3／3／13 | 真實歷史區段 | 另一支獨立程式重算後逐值比對；檢定尾機率用公開數學常數 | A03（顯示 A06） | 部分：僅空資料與數學 | stats_extra、stats_main、ui_stats、ui_stats_page |
| F | 來源抓取與解析、robots、主機限制、拒絕停讀與等候、下載完整性 | data.fetch、robots、index、download、daily | 1／1／96 | 實際取得並保存的來源回應原文（含回應標頭）；拒絕與中斷僅在實際發生時有樣本 | 以保存的原回應重放解析；主機與路徑限制靜態核證；沒有實際發生的錯誤回應維持未驗 | A02（安全 A08） | 部分：僅靜態 | data_daily、data_due、data_pipeline、g8_data_daily、g8_data_due |
| D | 匯入、完整性、衝突隔離、歷史不覆寫、缺期與過期判定、更新紀錄 | data.draws、quality、update、due、runs、schedule | 7／13／125 | 真實官方年度檔與每日實際取得的頁面；真實執行紀錄與系統時間 | NAS 以真實資料執行並核對列數與雜湊；壞列與衝突分支真實資料做不到，只能靜態核證或維持未驗 | A02 | 部分：空資料狀態與常數 | data_acceptance、data_corroboration、data_due、data_official_format、data_pipeline、g8_data_acceptance、g8_data_official_format、g8_data_pipeline、g8_ui_update_overview、ui_health、ui_update_overview |
| K | 快照、還原、備份、檔案鎖、Windows 分支 | data.snapshot、lock、owner_pc | 5／3／20 | NAS 與私人電腦的真實資料目錄 | 實機備份、還原、演練並比對雜湊；空資料快照竄改已補；Windows 分支在真實 Windows 執行 | A02 | 部分 | data_nas、nas_owner_pc |
| C | 密文包往返、竄改、時效、簽章、發布許可逐列檢查 | data.bundle、publish、blobstore | 0／15／28 | 正式產生器的真實金鑰（已可）；含列的內容需 NAS 真實資料 | 金鑰往返與逐位元組竄改已補；逐列來源許可在 NAS 以真實資料核對彙總；偽造時間與來源紀錄的分支靜態核證 | A08 | 部分：密碼與簽章可以 | data_bundle、g8_data_bundle |
| R | 私人庫寫讀、權杖處理、重試與轉址、接收 session 隔離與時限、不記錄秘密 | githubstore、reader、ui.remote、owner_pc | 9／4／45 | 實際簽發的唯讀與寫入權杖、實際私人庫、實際瀏覽器 | 實機往返與人工核對；固定主機、不記錄、不快取用靜態核證 | A08 | 部分：僅靜態 | data_github_store、g8_ui_remote_data、nas_check_store、ui_remote_data |
| N | NAS 安裝、升級、回退、演練、一鍵流程、DSM 監看、回報不含秘密 | deploy/nas | 1／7／60 | 實機執行紀錄與 DSM 實際輸出 | NAS 實機執行並比對回報；回退與故障分支靜態核證 | A02 | 部分：僅靜態與時段窮舉 | nas_install、nas_one_key |
| U | 頁面行為、手動輸入、記錄與設定匯入匯出、上傳上限、顯名、提示 | streamlit_app、ui | 31／17／43 | 正式部署上的真實資料與實際上傳檔案 | A06 於正式環境人工核對；產品自產的檔案往返已補；靜態核證 | A06 | 部分：不需資料的頁面行為可以 | bought、g8_ui_analysis、g8_ui_local_data、ui_analysis、ui_app、ui_attribution、ui_beta、ui_local_data、ui_pass_ratio、ui_profile、ui_records、ui_upload_guard |
| T | 儲存庫閘門、任務紀錄、租約、稽核結論與狀態推送 | tools/check_repo.py、tools/status.py | 10／1／40 | 真實 CHECKPOINT、Issue 留言、PR 與提交紀錄（實際取得） | 以真實紀錄實際執行、改壞真實副本做竄改測試；沒有實例的錯誤型態靜態核證 | A04（稽核 A07） | 可以（不需開獎資料）；缺實例的型態不可 | check_repo、status |
