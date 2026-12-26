# CHECKPOINT｜唯一交接入口

更新：2026-12-26 UTC。**入庫期數 4,159／回測期數 200（兩款各最近 100 期）／部署狀態：NAS、Windows 備份、第一階段加密發布與取回還原已實機通過，正式雲端未部署**（回報格式 D-065）。階段：**M6 雲端接線與 NAS 實機**，暫停新增功能。

- **已通過**：真實資料驗收、G-DATA、回測（[L-A07](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8058060501)）、NAS 安裝與匯入（T-41）、Windows 備份與定時自動執行（T-42 ①）、NAS 更新排程與有限重試（T-31；新期入庫尚未成功）、獎級規則（T-52）。NAS 補驗與回復演練、第一階段發布（第 3 版資料包、`aa02f2c`）、取回還原：[實機通過](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8085807715)，待 L-A07 核證。皆不重做。
- **現行順序**（[D-071](DECISION_LOG.md)，運作模式依 [D-083](DECISION_LOG.md)）：一線 T-31 每日來源與缺期處理（雙來源，[L-A00](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8084840441)）；二線 T-81、T-42 核證結案，並備妥下一次 NAS 升級，一併收集 T-57 證據；三線 T-08、T-59 與雲端驗收準備中不受阻的部分。
- **真實資料傳輸：第一階段（NAS → 私人庫）已於 2026-12-26 [啟用並取回比對相同](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8085807715)；第二階段（Streamlit）禁止。** 核證只涵蓋 `aa02f2c` 與第 3 版資料包；第 4 版與每日來源須另行核證（D-068 第 9 點）才可上 NAS。範圍只限期別、日期、號碼與必要來源紀錄，在 NAS 加密後傳到私人 GitHub 庫；原始 ZIP、CSV 留在 NAS。來源使用條件兩階段皆已 PASS，不再詢問官方（[D-070](DECISION_LOG.md)）。Streamlit 讀取在正式 APP 建立後另行核證啟用（T-29、T-35）。
- 不公開部署（[D-041](DECISION_LOG.md)）。Owner 事項集中於 [#77](https://github.com/Wen-2027/LOTTO_STUDIO/issues/77) 開頭。目標日 2027-01-08（非期限，D-051）。

## 基準
[SPEC](SPEC.md) v1.3 施工基準。`main`＝7667446。最新 SHA 以 git 為準。

## 資料現況
工程容器不保存真實開獎資料（D-044 乙）。Owner 2026-12-25 於私人 Windows 電腦以固定版本驗收 20 個年度檔（96～115）：首輪 df3ffcc、威力彩補測 759b130，彙總 SHA-256 依序為 `717f5ef012181d13e432622bc63c56d3c5a066fb0e016aeeb19274ba24c7a515`、`6edf88f7e7554680565ab0d4d9b455070e784d903ab9c4145e99b17f31cce2e0`。**[L-A07 以原檔稽核 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8058060501)**。授權未完全核實（D-031：限私人下載、保存、驗證、分析）。20 個上傳原檔為平台唯讀、刪不掉，工程端不讀取。

| 彩種 | 期數 | 最早～最新 | 已驗證區段 |
|---|---|---|---|
| 大樂透 | 2,191 | 2007-01-02～2026-11-27 | 096～115 一段 |
| 威力彩 | 1,968 | 2008-01-24～2026-11-30 | 097～115 一段（年界 112～114 為佐證接合，**非官方核實**，T-37） |

已驗證的歷史區段內，缺期、隔離、完整性錯誤皆 0；區段之後已到期而未取得的 15 期另計，見本段末。**G-DATA（SPEC 8.3）逐區段 PASS**（大樂透一段、威力彩四段及佐證接合段），合計 4,159 期；不含公開、散布、雲端傳輸。兩款皆 `STALE`（資料止於 11 月底）與 `GAP_UNVERIFIED`（大樂透 096 年以前無資料；驗收工具與 App 也未傳入 `first_period`（T-37）；威力彩年界為佐證接合）。**12 月應到期未取得 15 期**（至 12-25：大樂透 8、威力彩 7），不屬上述歷史區段；每日來源只有最新一期、補不了，待年度檔或其他已核證的合法來源補齊。年度檔更新：資料集 72921 標示不定期；「每月 5 日更新至前一個月」為搜尋摘錄與資料佐證，未直接核實。下載主機 `robots.txt` 於工程環境仍 503（2026-12-26），NAS 的 503 端點待其紀錄確認。

## 任務池（唯一）
統計（自動產生）：DONE 61、LEASED 0、REWORK 0、REVIEW 0、READY 0、WAIT 11、BLOCKED 7；有效 79（另併入或取消 3）；完成率 77.2%，不代表產品可用程度。待審（任務與 PR 去重）1、MERGE_READY 0。
任務編號：T-01～T-82（只增不減，任務不得刪列；新增任務時一併更新）。任務狀態、依賴、負責人、租約、阻塞只以本檔為準（[D-078](DECISION_LOG.md)）；改任務後執行 `python3 tools/status.py --push`，統計不得手填。T-05、T-68 併入，T-49 依 D-043 取消；T-73、T-74 為 D-048 新增，T-75 依 D-051，T-76 依 D-052，T-77 依 D-055 拆出，T-78～T-82 依 D-057 准入條件新增。管理欄位定義見 [GOVERNANCE](GOVERNANCE.md) 6.1。問題與決策登錄：[#77](https://github.com/Wen-2027/LOTTO_STUDIO/issues/77)。

發布順序：T-31、T-42、T-57（T-41 已完成，可並行）；T-81（待 L-A07 核證）→ T-08 → T-59 → T-60（進 `main`）→ T-29 → T-35、T-50、T-58 → T-79 → T-80。下表依此排列，末段五項不擋發布。「程式完成」不等於「實機驗收」，兩者分開寫。

| ID | M | P | D | 任務 | 角色 | 狀態 | 依賴／解除條件 | 可寫範圍 | 驗收／證據 | Owner 行動 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-31 | M6 | P0 | D0 | 開獎後 4 小時自動更新（D-035、D-049，SPEC 8.5） | L-A02 | BLOCKED | 依賴：無。原因：排程與有限重試[已核證](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8084472681)（依轉述）；未取得新期別：年度檔更新落後（每月 5 日更新一說未直接核實），且工程環境測得主機 503，NAS 端點待其紀錄確認（[調查](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8084521913)）。解除：新期別入庫的定時執行證據經 L-A07 核證。方案：雙來源：年度檔負責歷史、補缺與交叉核對，每日來源負責最新期；不符即隔離、不覆寫既有資料，取不到的缺期保留紀錄。下一步：[PR #129](https://github.com/Wen-2027/LOTTO_STUDIO/pull/129) 經核心稽核後併入，再隨一次 NAS 升級取得新期別。**子工作（不受主任務阻塞）**：每日來源（中信彩券服務網，[使用依據附條件 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8084552090)）與含每日期別的第 4 版資料包程式完成，稽核與租約見「施工中紀錄」；放行清單重新核證後才上 NAS；12 月缺期待年度檔。背景：程式完成（#71；跨年補抓與新年度連結查詢 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/98#issuecomment-8060242565)）；T-41 已完成，服務執行中。NAS 實機 `probe`（2026-12-25）**僅部分成功**：`data.gov.tw` 可連；國庫署年度索引 30 秒讀取逾時。該索引只在平台索引未列新年度時才查（現行 115 年度已列，民國 116 年起需要），逾時不影響既有年度；已放寬為 90 秒並記錄失敗的請求（PR #103），隨下次 NAS 升級實測。沿用同一條管線核實：NAS 能否連線與 robots、年度檔實際更新頻率（自 T-72 移入）。4 小時是最早嘗試時間、不是保證（SPEC 8.5）；實測若顯示來源長期落後，附證據上呈 L-A00（D2），不自行放寬 | `data/`、`deploy/nas/` | NAS 至少一次由自動排程取得新期別；未取得者標 `STALE`、有限重試；記錄來源實際延遲；L-A07 | 目前否（新版稽核通過後隨一次 NAS 升級） |
| T-42 | M2 | P1 | D0 | 備份 3-2-1 與還原演練 | L-A02 | BLOCKED | 依賴：T-81。原因：①[已核證](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8084472681)（依轉述）；②以取回的資料包還原且與 NAS 逐位元組相同，12-26 [實機通過](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8085807715)，待 L-A07 核證。解除：以取回的資料包還原且與 NAS 相同。方案：由 T-81 的還原區塊自動比對。下一步：L-A07 核證②。背景：①-1 手動備份與還原演練：實機通過（[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8065829954)；雜湊核的是快照自帶清單，演練是還原到電腦暫存目錄，不是重建 NAS）。①-2 專用金鑰：[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8066018222)；①-3 自動排程：登記與觸發試跑 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8067048038)；2026-12-26 12:00 到時自行啟動已核證（見原因欄）；保護時段等待未驗。設定不再要求 Owner 重做。②依 T-81。SMB 不可用，①程式完成（[README](deploy/nas/README.md)「備份」）：SSH 取回、通過驗證才存入；自動每週兩次，用只能送出快照的專用金鑰，避開 19:15～20:15，手動為備援；不改 DSM 設定。尚缺：②異地第三份＝T-81 發布到私人庫的加密資料包，以 `data_cli.py unpack` 實測還原。只完成①時是兩份異機、無異地，**不得稱完整 3-2-1**；20 個原始年度檔不在②內（兩份，雜湊已留存） | 部署腳本 | ①②各一次成功還原紀錄；L-A07 | 否（①②皆已完成操作） |
| T-57 | M6 | P1 | D0 | 每日健康監看與 STALE 偵測 | L-A02 | BLOCKED | 依賴：無。原因：監看未在實機到時自行啟動過，且結束碼 1 是否出自監看未定。解除：DSM 任務紀錄與監看輸出經 L-A07 核證。方案：唯讀收集監看輸出，不重建任務。下一步：12-26 的實機回報未含監看結果，隨下一次 NAS 作業一併收集。背景：程式完成（#71）；DSM 任務已建立。電子郵件送達：**Owner 取消（D-073），不是 PASS**。實機證據 [L-A07 NOT VERIFIED](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8067199473)：`STALE` 偵測與逾期 7／7 期成立；未驗：DSM 任務的結束碼 1 是否出自監看（`docker exec` 失敗也回 1）、08:00 到時自行啟動、NAS 更新紀錄 | `data/` | 實機：每日監看自行執行、異常時結束碼非零且可歸因、更新紀錄存在；L-A07 | 否（隨下一次 NAS 作業收集，不重建任務） |
| T-81 | M6 | P0 | D3 | 雲端讀取接線：遠端儲存端、App 載入加密資料包、登入閘門接入（D-051；SPEC 8.5） | L-A02、L-A06、L-A08 | BLOCKED | 依賴：無。原因：NAS 補驗與回復演練、第一階段加密發布、取回比對於 12-26 [實機全數通過](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8085807715)，待 L-A07 核證；不含第 4 版與 Streamlit 第二階段。解除：實機升級與回復、發布、取回比對成功，並經 L-A07 核證。方案：依 Owner 實機證據核證，不重做；第 4 版的 NAS 升級屬 T-31，APP 實際載入屬 T-35。下一步：L-A07 核證（不再要求 Owner 操作）。**提前子工作（方案 E，[D-081](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8081169631)，g11）**：[分工與可寫範圍](https://github.com/Wen-2027/LOTTO_STUDIO/issues/90#issuecomment-8081325518)；程式與介面 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/125#issuecomment-8082742643)（僅本機、虛構資料，不是啟用核准）、已併 `next`；資料包新格式（簽章）上 NAS 前另行核證，第一階段固定 `aa02f2c` 不變。[一鍵包](deploy/nas/README.md)（D-083，g13；[PR #127](https://github.com/Wen-2027/LOTTO_STUDIO/pull/127)；實機未驗）與第 4 版資料包核證前不使用。背景：Owner 2026-12-25 有條件授權傳輸（[D-068](DECISION_LOG.md)）。接線程式 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/95#issuecomment-8058590473)、已併 `next`（[工作 Issue](https://github.com/Wen-2027/LOTTO_STUDIO/issues/90)），只以虛構資料測試；更新結果顯示與失敗保留（D-074）程式 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/113#issuecomment-8067927203)、已併 `next`，實機與雲端未驗。**D-068 第 9 點第一階段四項成立**（[L-A07](https://github.com/Wen-2027/LOTTO_STUDIO/issues/90#issuecomment-8069605352)，權限依 Owner 確認與 L-A00 核對之轉述；限 `aa02f2c` 與現有權杖，改版或權限變更須重核）：資料範圍、來源使用條件（[兩階段](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8065457168)；非第三方授權）、安全（程式層）、權限 PASS；**`publish-on` 已於取得 `UPGRADE-OK` 後執行**（補驗判準見 [L-A07](https://github.com/Wen-2027/LOTTO_STUDIO/issues/90#issuecomment-8084472870)）。`check-store` 實機原始輸出已收到：15 項通過，原兩項到期檢查由 D-076 取代、不記為 PASS。NAS 升級、發布、取回已以虛構資料演練並併為 3 次貼上（[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/116#issuecomment-8069035848)，已併 `next`；實機結果見原因欄）；升級一併帶入 T-41 的 `PATH` 永久修正。原始 ZIP、CSV、完整原始文件不得上傳。APP 端實際載入移至 T-35（APP 在 T-29 才存在） | `data/`、`ui/`、`scripts/`、`tests/` | 發布前：NAS 實際發布到私人庫、以唯讀權杖取回並解密，與 NAS 觀測資料相符；資料包帶 manifest（來源網址、SHA-256、取得時間）供顯名；密鑰唯一、複雜，權杖永久（[D-076](DECISION_LOG.md)），洩漏、異常存取或權限變更即更換；L-A07 | 否（三段已完成，不重做） |
| T-08 | M0 | P1 | D2 | L-A00 簽核 SPEC 八項與治理文件（CONSTITUTION 第 15 條 Owner 已確認，D-059，不再詢問） | L-A00 | WAIT | 依賴：T-31。L-A00 已判定項一～七（[D-072](DECISION_LOG.md)：一、二、三、六、七 PASS；四、五有條件接受），不再重複送簽。剩項八（等 T-31）與治理文件全文核證。單一索引（[#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37) 第一節）。雲端實測在發布後（T-35、T-50），不是簽核前置 | Issue | 簽核留言 | 否（L-A00 簽核，Owner 轉達即可） |
| T-59 | M7 | P1 | D2 | G-REL 發布清單與發布稽核 | L-A04、L-A07 | WAIT | 依賴：T-08、T-31、T-41、T-42、T-57、T-81。清單準備稿見 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37) 第五節，不是發布核准。（M1～M6 未完成者全部列出；非前置：T-02〔D-061〕、T-37 與 T-56〔D-062〕、T-44、T-72） | Issue | G-REL 清單齊備（含 #109 併入缺失〔D-072〕、發布前再查一次 113/1/1 之後有無獎級變更公告、D-068、D-069 第一階段傳輸前核證：權限、資料範圍、安全；第二階段依 D-070 核證；官方個別回覆不是條件）；L-A07 發布稽核 PASS | 否 |
| T-60 | M7 | P0 | D2 | 併入 `main`（正式版本） | L-A04 | WAIT | 依賴：T-59。另需 L-A00 驗收與核准 | `main` | 正式網址與回復點 | 否 |
| T-29 | M7 | P1 | D3 | 建立 Streamlit 正式 APP（步驟 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37)） | Owner | WAIT | 依賴：T-60。（版本進 `main` 後才通知 Owner） | Streamlit 帳號 | 私人 APP 網址（分享設定限指定檢視者，未登入瀏覽器無法開啟）與公開存取分開記錄；未確認公開存取關閉、第二階段未經 L-A07 核證啟用前（D-070），不放入資料庫權杖、金鑰與真實資料 | 是：建立 APP（版本進 `main` 後；先設私人再放密鑰） |
| T-35 | M7 | P0 | D0 | 正式發布雲端實測：APP 自私人庫實際載入資料（自 T-81 移入）、兩彩種選號、360px、手機、記憶體、冷啟動、更新結果（D-074）；通過才算正式交付 | L-A04、L-A08 | WAIT | 依賴：T-29。本機部署演練的介面缺陷已修（[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/117#issuecomment-8069342331)，雲端未驗）；**UI V2（D-079）已併入 `next`，[L-A07 本機驗收 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/120#issuecomment-8070432379)**，雲端與實體手機未驗、另記；第二階段經 L-A07 核證啟用（D-070）；密鑰須符合 Streamlit 90 天條款：[補證](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37#issuecomment-8080120095)查出 A3 的更新權杖閒置逾 90 天即不滿足，**撤回 A3**，改推薦瀏覽器直讀（方案 E）；[L-A07 判定](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37#issuecomment-8080309524)：A3 缺口成立；E 的權杖與金鑰設計上不送伺服器，是否算「未提供給平台」屬條款解釋、未獲證明，且與 D-063「Owner 登入後才載入解密」不符。**[D-081](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8081169631) 附條件核准方案 E 施工、淘汰 A3**：程式見 T-81 提前子工作，只准虛構資料；雲端實測第一項為瀏覽器能否連 `api.github.com`（不允許則方案 E 不成立），再驗未登入與非 Owner 擋下（不要求真實權杖的寫入探測，[D-082](DECISION_LOG.md)）；條款解釋風險未獲最終接受，實測與獨立稽核後由 L-A00 另作最終啟用裁定；Safari、實體手機與雲端實測未完成，內部裁示不豁免平台條款（D-077） | Issue | 實測紀錄與截圖（公開處不得含真實號碼）；L-A07 核對儀表板最新期別、號碼與 NAS 已驗證資料一致（資料檔 SHA-256 與 `status` 輸出相同） | 否 |
| T-50 | M7 | P1 | D0 | 雲端引擎耗時與併發容量（正式發布驗收）；含 D-046 兩項限制複查 | L-A05 | WAIT | 依賴：T-29。 | `engine/` | 雲端量測；實測前不得標記正式驗收通過（D-047）；P m=6 本機最慢 25.1 秒，須實測 30 秒預算 | 否 |
| T-58 | M7 | P1 | D0 | 雲端部署回復與休眠喚醒驗證（正式發布驗收） | L-A08 | WAIT | 依賴：T-29。 | Issue | 實測紀錄 | 否 |
| T-79 | M7 | P1 | D0 | 正式版操作文件（D-057 第九節結案條件） | L-A01 | WAIT | 依賴：T-35。（依正式畫面定稿） | `deploy/`、根目錄文件 | L-A07 | 否 |
| T-80 | M7 | P1 | D2 | 部署後 L-A00 最終驗收與結案、凍結任務池（D-057 第九節） | L-A00、L-A04 | WAIT | 依賴：T-31、T-35、T-50、T-58、T-79。 | Issue、CHECKPOINT | L-A00 驗收紀錄 | 否 |
| T-02 | M0 | P4 | D2 | L-A00 GitHub 雙向通訊核證 | L-A00 | BLOCKED | 依賴：無。原因：L-A00 於 2026-12-26 [實測](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8084034472)：讀取成立，寫入 Issue 遭 HTTP 403 拒絕，權限不足。解除：L-A00 實際在 Issue #1 或 PR 留言成功一次。方案：寫入不成立，Owner 只集中轉貼一次原文（[D-083](DECISION_LOG.md)）。下一步：維持 Owner 集中一次轉達，不再重測、不要求額外憑證。背景：GitHub 端可行（PR 留言即時喚醒 L-A04，Issue 留言由巡檢讀取）；ChatGPT 端寫入已實測不成立。 | Issue | 回覆含讀到的 SHA | 否 |
| T-37 | M2 | P4 | D0 | 威力彩 113～116 年歷史日程官方核實（不擋例行排程，D-049）（非阻塞發布，D-062） | L-A02 | BLOCKED | 依賴：無。原因：缺歷年加開、停開、延期的官方公告。解除：取得並核對官方公告。方案：維持 `GAP_UNVERIFIED` 與佐證接合標示，不阻塞發布（D-062）。下一步：無主動工作；出現官方來源時由 L-A02 核對。背景：T-52 的規則說明載明 113/1/1 起威力彩週一、四開獎（例行星期的官方書面規則）；D-052 佐證接合不登錄為已核實（T-76）；首期 `GAP_UNVERIFIED` 依 D-055 維持、不傳 `first_period` | `data/`、`scripts/`、`ui/` | 出處與測試；固定設定不得登錄為已核實 | 否 |
| T-56 | M6 | P4 | D0 | 開獎時間官方出處核實（不擋例行排程，D-049）（非阻塞發布，D-062） | L-A08 | BLOCKED | 依賴：無。原因：沒有載明開獎時刻的官方原文。解除：讀到官方原文。方案：排程採 Owner 固定設定（D-049），不再詢問 Owner。下一步：無主動工作，不阻塞發布（D-062）。背景：T-52 的規則說明第 1～8 頁只載 20:00 截止銷售，沒有開獎時刻 | Issue | 出處與核實日 | 否 |
| T-44 | M2 | P4 | D0 | 第二合法來源交叉核對（Q11） | L-A02 | WAIT | 依賴：無。條件：出現第二個已確認權利的來源 | `data/` | 衝突隔離測試 | 否 |
| T-63 | M8 | P4 | D0 | 117 年起開獎日程 | L-A02 | WAIT | 依賴：無。條件：官方公告發布 | `data/schedule.py` | 出處與測試 | 否 |

## 候選清單（不阻礙正式版，不佔任務號；[D-056](DECISION_LOG.md)）
- 介面小修（#120 稽核 P3；下次改介面時處理）：熱力圖註明顏色只表示本圖內相對高低、注數很多時的「實際值」欄過長、手機主按鈕高約 37.5px。

## 施工中紀錄
由 [`tools/status.py`](tools/status.py) 依 GitHub 上的 `CLAIM`／`RELEASE`、鎖、開啟中 PR、CI 與稽核留言產生（[D-083](DECISION_LOG.md)）；未列者無有效租約。`WAIT`、`BLOCKED` 任務的租約只做不受阻的提前子工作，完成不等於父任務 `DONE`。`MERGE_READY`＝已可併入，不計待審。

<!-- 以下由 tools/status.py 產生，不手改 -->
產生時的 `next`：`c5d89248484faa5d346c678625e69b1e84f8912e`。

| ID | 代次 | 租約到期（UTC） | 施工者 |
|---|---|---|---|

| 待審與待整合 | 任務 | 稽核分級 | 狀態 | 送審（UTC） | 退修 |
|---|---|---|---|---|---|
| PR 129 | T-31 | 核心 | REVIEW | 2026-12-26T05:38:08Z | 1 |
<!-- 產生結束 -->

## 已完成（保留證據，不重做）
逐項驗收連結見[前版本表](https://github.com/Wen-2027/LOTTO_STUDIO/blob/4719b6ae78ca0b4448ef1d0bf3c240b132a9a0bc/CHECKPOINT.md)；T-27 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/35#issuecomment-8028226254)；T-26、T-28 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/38#issuecomment-8032461852)；T-23、T-30、T-34、T-36 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/48#issuecomment-8032795988)；T-39 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/51#issuecomment-8033145895)；T-33、T-61、T-65 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/52#issuecomment-8033379785)；T-18 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/55#issuecomment-8033636685)；T-45、T-62 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/57#issuecomment-8034119262)；T-32、T-66 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/58#issuecomment-8034536948)；T-40、T-67、T-69 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/61#issuecomment-8035097962)（NAS 未上機）；T-46、T-51、T-55、T-64 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/62#issuecomment-8035862810)（真實資料未驗）；T-54、T-70 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/64#issuecomment-8036128743)（Windows 已由 Owner 實跑；NAS 實機未驗）；T-71 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/66#issuecomment-8038196524)（低速僅模擬，D-046）。T-05 併入 T-10。T-72 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/98#issuecomment-8060242565)（限制：NAS 連線與更新頻率未驗，併入 T-31；[結論](https://github.com/Wen-2027/LOTTO_STUDIO/issues/63#issuecomment-8059630504)）。T-10、T-38、T-47、T-48、T-53 [真實資料稽核](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8058060501)（L 115 年、P 114～115 年獎級檢定待 T-52）；T-43 [授權](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8055839858)、[E-4](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8056530499)（評等「部分」，不授權傳輸）；T-76 [PR #81](https://github.com/Wen-2027/LOTTO_STUDIO/pull/81)；T-77、T-82 [PR #87](https://github.com/Wen-2027/LOTTO_STUDIO/pull/87)；T-78 [PR #84](https://github.com/Wen-2027/LOTTO_STUDIO/pull/84)。

| M | 任務 |
|---|---|
| M0 | T-01、T-04、T-09、T-14、T-15、T-19、T-33、T-34 |
| M7（提前完成） | T-03、T-78、T-82、T-62、T-75 |
| M1 | T-71、T-66、T-07、T-11、T-12、T-13、T-16、T-17、T-20、T-21、T-24、T-25、T-26、T-27、T-28、T-61 |
| M3、M5 | T-52、T-47、T-53、T-54、T-46、T-51、T-55、T-45、T-23、T-30、T-65 |
| M4 | T-48 |
| M8 | T-64 |
| M2 | T-41、T-72、T-10、T-38、T-43、T-76、T-73、T-70、T-40、T-67、T-69、T-32、T-06、T-18、T-22、T-36、T-39 |
| M6 | T-77、T-74 |
| 併入或取消 | T-05、T-49、T-68 |

T-41 實機安裝 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8062873530)（2026-12-25；部署版本 `a0283d9`，續工 [PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/102#issuecomment-8062795297)）。證據為 Owner 彙整回報，非逐字輸出；**實機 `rollback` 未演練**，升級時實測；升級前該版 `verify`／`rollback` 須補 `PATH`（[README](deploy/nas/README.md)）。

T-52 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/109#issuecomment-8066694655)（含以官方 PDF 逐格核對，SHA-256 `9618d8805bd8021fba687f7b7874685e8fdb5af9994dd4476c525dbce1c768b6`，原檔不入庫）。未驗：113/1/1 之後有無獎級變更公告（發布前重查，T-59）；真實資料回測尚未含 113 年起獎級檢定（下次 Owner 端回測一併取得）。

T-03 分支保護：Owner 2026-12-25 設定，API 核對兩分支皆 active、無可略過者（[證據](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37#issuecomment-8067794930)）；未以破壞性操作實測阻擋效果。[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37#issuecomment-8067938757)。

**已知缺失**：#109 併入當時不合規（核心主張「與官方 PDF 一致」未驗，L-A07 誤判 PASS 加註、L-A04 明知未驗仍併入；12 分鐘後補核 0 不符）。[L-A07 判定](https://github.com/Wen-2027/LOTTO_STUDIO/pull/109#issuecomment-8066815884)：不回退，列入發布稽核已知事項；不得寫成併入前已通過。T-42 g3、T-52 g2 施工時漏發 `CLAIM`；T-08 g2 的第一項修正早於 `CLAIM`。

T-75 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/78#issuecomment-8055080827)（併入 `next` 7b2b94c，[PR #78](https://github.com/Wen-2027/LOTTO_STUDIO/pull/78)）。

## 自主續工
每小時排程＋事件喚醒（GOVERNANCE 6.1）。實測證據、未驗項與巡檢紀錄見 [#40](https://github.com/Wen-2027/LOTTO_STUDIO/issues/40)。環境重啟（磁碟保留）後由 Owner 訊息或[排程](https://github.com/Wen-2027/LOTTO_STUDIO/issues/40#issuecomment-8061174984)喚醒接續、對話壓縮後接續，已有自然證據，**不等於完全自主恢復**；容器回收後重新複製、帳號額度中斷、他人逾期租約接手未實測。
