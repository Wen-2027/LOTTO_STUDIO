# CHECKPOINT｜唯一交接入口

更新：2026-12-27 UTC。**入庫期數 4,159／回測期數 200（兩款各最近 100 期）／部署狀態：NAS 已升級 `19951fd`（[Owner 實機回報 ONE-KEY-OK](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8112849070)，12-27 13:23 台北；L-A07 未核證）；手機驗收**未通過**（[雙欄超出畫面、每台裝置要輸入憑證](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8112897006)）；每日暫存 2 期另計；前版 `befb076` 第 4 版加密發布與取回比對實機通過並經 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8087843199)（當時每日資料列尚未實傳）、Windows 備份通過，`main` 已發布，正式 APP 已建立並設私人（Owner 確認），現行 APP（瀏覽器直讀，D-081）已載入歷史資料 4,159 期（Owner 實機，L-A00 轉述，L-A07 未核證），免憑證方式未啟用（D-097 程式已併入 `main`；Owner 12-26：暫留現行 APP、不新增帳號）**（回報格式 D-065）。階段：**M6 雲端接線與 NAS 實機**，功能補齊依 D-102。

- **已通過**：真實資料驗收、G-DATA、回測（[L-A07](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8058060501)）、NAS 安裝與匯入（T-41）、Windows 定時備份與異地還原（T-42）、NAS 更新排程與有限重試（T-31；新期自動入庫尚未驗收）、獎級規則（T-52）。NAS 補驗與回復演練、第一階段發布（第 3 版資料包、`aa02f2c`）、取回還原：[實機通過](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8085807715)，[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/90#issuecomment-8085856336)（依轉述）。皆不重做。第 4 版：升級、回復演練、發布、取回比對[實機回報 `OK 0`](https://github.com/Wen-2027/LOTTO_STUDIO/issues/139)，[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8087843199)（T-81／D-068⑨；當時每日資料列尚未實傳）。
- **真實資料原則（[D-089](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8088518139)，撤銷 D-088 例外）**：假資料、模擬資料、虛構開獎形狀測試輸入全面禁止（含單元、整合、安全、效能測試與 ABSTRACT 改名）；較 `CONSTITUTION` 第 4 條嚴，依 D-089。假回應、假權杖與金鑰、虛構紀錄、模擬系統輸出、編造時間亦禁止（[L-A00 適用範圍裁定](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8088961538)）。既有檢查不刪除：違規者原樣移至 [`tests/pending_real_data/`](tests/pending_real_data/README.md)、不執行；清冊 765 項中 105 項照跑、**660 項未驗**（114 項僅有未核證的縮減版、546 項未執行），84 個產品檔以雜湊凍結（改動須附理由並經稽核；凍結不等於防護）。分組核證需求見 [`GROUPS.md`](tests/pending_real_data/GROUPS.md)。替代核證（真實資料、精確組合計算、靜態不變量）由 L-A04 安排、L-A07 核證。**發布條件（[D-092](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8090295040)，現行依據）**：只卡實際啟用功能的必要正確性、安全、私人存取、資料完整性與回復能力；不要求 652 項全部核證；進階功能未核證者停用或限制，非必要測試後補，未驗不標 PASS。[D-093](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8090781186) 再將非必要待驗全部移上線後。[分級](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8089640714)與 [C2 裁定](https://github.com/Wen-2027/LOTTO_STUDIO/pull/157#issuecomment-8090208783)（核心 428、須實跑 167、可補回 28〔已補 18、7 項回報無法合規補回〕、有條件放行 24〔靜態，非實測〕、阻擋 4、待補 1）保留為紀錄。回測精確基準的接線待真實資料核證。CI 綠燈只代表可執行部分通過，不是完整驗收。以虛構資料取得的結果（含 [#140](https://github.com/Wen-2027/LOTTO_STUDIO/pull/140)）不作驗收，既有真實資料驗收不重做。
- **現行順序**（[D-093](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8090781186)、[D-092](DECISION_LOG.md)；原則一條施工線、不與 STOCK_FUND 競爭資源）：①已完成：發布稽核與併入 `main` ②私人 APP 已建立（新 APP 可用前保留）；資料接線依 D-097：~~L-A07 核證 → `main`~~（完成，PR 172／173）→ NAS 已升級 `19951fd`（Owner 回報）→ Owner 一次性帳號設定（Owner 12-26 暫緩：不新增帳號，不再詢問）。③上線後補驗。④主線（[D-105](DECISION_LOG.md)；一次一條）：缺 13 期合法來源、新期自動入庫與 APP 顯示（12-29 唯讀收證）、手機修正（單欄已發布，待複驗）、免逐裝置憑證方案 → 其後 T-83 研究擴充；T-50 量測後補，不阻塞。核證工具[32／32 PASS、0 FAIL](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8090715108)（L-A00 轉述摘要；**L-A07 未獨立核證**；coverage partial，D7～D9、B5、X1～X6 不含）。NAS 更新、監看、備份照常維持。
- **真實資料傳輸：第一階段（NAS → 私人庫）已於 2026-12-26 [啟用並取回比對相同](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8085807715)；第二階段：現行 APP 以瀏覽器直讀（D-081）載入私人庫加密資料包（Owner 回報已載入，雲端行為上線後補驗）；D-097 免憑證方式（部署庫）未啟用，啟用前不向部署庫轉移。** 每日來源與第 4 版資料包已依 D-068 第 9 點[核證](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8087281669)（限 `befb076` 與現有權杖），NAS 已升級。範圍只限期別、日期、號碼與必要來源紀錄，在 NAS 加密後傳到私人 GitHub 庫；原始 ZIP、CSV 留在 NAS。來源使用條件兩階段皆已 PASS，不再詢問官方（[D-070](DECISION_LOG.md)）。 **免憑證部署（D-097，未啟用）**：NAS 直接寫簽章資料到隔離帳號的私人部署庫；程式 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/172#issuecomment-8092689307)、已併入 `main`；待 NAS 升級、一次性設定。GitHub 不放任何金鑰。
- 不公開部署（[D-041](DECISION_LOG.md)；不另交付預覽版或 Beta，[D-085](DECISION_LOG.md)）。Owner 事項集中於 [#77](https://github.com/Wen-2027/LOTTO_STUDIO/issues/77) 開頭。目標日 2027-01-08（非期限，D-051）。

## 基準
[SPEC](SPEC.md) v1.3 施工基準。NAS 現行版本 `19951fd`（Owner 回報，L-A07 未核證；含 NAS 端每日讀取窗與停止狀態；前版 `a2e71a7`）。最新 SHA 以 git 為準。

## 資料現況
工程容器不保存真實開獎資料（D-044 乙）。Owner 2026-12-25 於私人 Windows 電腦以固定版本驗收 20 個年度檔（96～115）：首輪 df3ffcc、威力彩補測 759b130，彙總 SHA-256 依序為 `717f5ef012181d13e432622bc63c56d3c5a066fb0e016aeeb19274ba24c7a515`、`6edf88f7e7554680565ab0d4d9b455070e784d903ab9c4145e99b17f31cce2e0`。**[L-A07 以原檔稽核 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8058060501)**。授權未完全核實（D-031：限私人下載、保存、驗證、分析）。20 個上傳原檔為平台唯讀、刪不掉，工程端不讀取。

| 彩種 | 期數 | 最早～最新 | 已驗證區段 |
|---|---|---|---|
| 大樂透 | 2,191 | 2007-01-02～2026-11-27 | 096～115 一段 |
| 威力彩 | 1,968 | 2008-01-24～2026-11-30 | 097～115 一段（年界 112～114 為佐證接合，**非官方核實**，T-37） |

已驗證的歷史區段內，缺期、隔離、完整性錯誤皆 0；區段之後已到期而未取得的 13 期另計，見本段末。**G-DATA（SPEC 8.3）逐區段 PASS**（大樂透一段、威力彩四段及佐證接合段），合計 4,159 期；不含公開、散布、雲端傳輸。兩款年度檔資料皆 `STALE`（止於 11 月底）與 `GAP_UNVERIFIED`（大樂透 096 年以前無資料；驗收工具與 App 也未傳入 `first_period`（T-37）；威力彩年界為佐證接合）。

**12 月缺期**：至 12-25 原缺 15 期（大樂透 8、威力彩 7）；12-26 23:09 台北手動每日更新後**缺 13 期（大樂透 7、威力彩 6）**。正式歷史入庫仍 **4,159** 期，每日暫存**另計 2 期**（大樂透 12-25、威力彩 12-24；與年度檔不連續、不進統計與回測）。補法：NAS 排程持續嘗試年度檔；若 2027-01 上旬年度檔含 12 月而 NAS 仍取不到，由 Owner 以瀏覽器下載匯入一次（D-030）。每日來源只有最新一期、補不了。年度檔更新：資料集 72921 標示不定期；「每月 5 日更新至前一個月」為搜尋摘錄與資料佐證，未直接核實。

手動更新（12-26 23:09）與後續證據分層，**不合併為一項 PASS**（以下皆 Owner 回報、原始輸出未附、L-A07 未核證）：

| 層 | 證據 | 結果 |
|---|---|---|
| 每日下載 | `status=ok`、`stored L、P` | 回報成功 |
| 年度下載 | `cdn.taiwanlottery.com.tw/robots.txt` HTTP 503；`ONCE_EXIT=4` | 失敗（根因未查明） |
| 資料包產生 | 快照 `20261226T150949Z` | 回報成功 |
| 遠端發布 | 大小行 693799 bytes、4 成員（由程式推得：只在寫入私人庫成功後輸出）；未取回比對 | 回報成功（推得） |
| APP 顯示 | 無 | 未驗 |
| 定時自動更新 | 無 | 未驗（12-29） |

## 任務池（唯一）
統計（自動產生）：DONE 70、LEASED 0、REWORK 0、REVIEW 0、READY 0、WAIT 8、BLOCKED 5；有效 83（另併入或取消 3）；完成率 84.3%，不代表產品可用程度。待審（任務與 PR 去重）0、MERGE_READY 0。
任務編號：T-01～T-86（只增不減，任務不得刪列；新增任務時一併更新）。任務狀態、依賴、負責人、租約、阻塞只以本檔為準（[D-078](DECISION_LOG.md)）；改任務後執行 `python3 tools/status.py --push`，統計不得手填。T-05、T-68 併入，T-49 依 D-043 取消；T-73、T-74 為 D-048 新增，T-75 依 D-051，T-76 依 D-052，T-77 依 D-055 拆出，T-78～T-82 依 D-057 准入條件新增。管理欄位定義見 [GOVERNANCE](GOVERNANCE.md) 6.1。問題與決策登錄：[#77](https://github.com/Wen-2027/LOTTO_STUDIO/issues/77)。

發布順序（D-093）：資料接線 → 上線（T-29、T-59、T-60 已完成）；T-08、T-31、T-35、T-50、T-58、T-79、T-80 上線後補，不擋發布。下表依原列序；末段五項不擋發布。「程式完成」不等於「實機驗收」，兩者分開寫。

| ID | M | P | D | 任務 | 角色 | 狀態 | 依賴／解除條件 | 可寫範圍 | 驗收／證據 | Owner 行動 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-31 | M6 | P0 | D0 | 開獎後 4 小時自動更新（D-035、D-049，SPEC 8.5） | L-A02 | BLOCKED | 依賴：無。**D-092：不擋基本功能發布**（資料明示 `STALE`、日期、缺期）；NAS 更新、監看、備份照常。原因：12 月缺 13 期（大樂透 7、威力彩 6）；年度檔下載失敗（12-26 00:30～03:30 四次 503，[#139](https://github.com/Wen-2027/LOTTO_STUDIO/issues/139)；23:09 手動再遇 cdn `robots.txt` 503）；每日來源僅手動入庫一次（Owner 回報），**尚無定時自動入庫證據**；NAS 現行版本只讀到期未滿 24 小時的期別（修正 [#183](https://github.com/Wen-2027/LOTTO_STUDIO/pull/183) 已隨 `19951fd` 上機，Owner 回報）。分層見「資料現況」。解除：新期別入庫的定時執行證據經 L-A07 核證。方案：雙來源：年度檔負責歷史、補缺與交叉核對，每日來源負責最新期；不符即隔離、不覆寫既有資料，取不到的缺期保留紀錄。下一步：① L-A07 核證 [NAS 升級回報](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8112849070)（不重跑；`main` 不可退回 `678c587` 或更早）② 12-29 13:15 後、19:15 前收集唯讀證據，驗收 12-28 威力彩期自動讀取（不重演練、不退版）③ 缺 13 期[查核結果](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8115708845)：目前無可用自動途徑，等年度檔（L-A02／A08；[歷史查詢入口](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8113443519)、[API 候選](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8113499444)；不繞過 robots、403、503、條款）。**子工作（不受主任務阻塞）**：每日來源（中信彩券服務網，[使用依據附條件 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8084552090)）與含每日期別的第 4 版資料包已併 `next`（[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/129#issuecomment-8085978830)，NAS 實機未驗）；已隨 `befb076` 上 NAS；12-26 手動更新的資料包含每日檔（未取回比對）；12 月缺期待年度檔。背景：程式完成（#71；跨年補抓與新年度連結查詢 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/98#issuecomment-8060242565)）；T-41 已完成，服務執行中。NAS 實機 `probe`（2026-12-25）**僅部分成功**：`data.gov.tw` 可連；國庫署年度索引 30 秒讀取逾時。該索引只在平台索引未列新年度時才查（現行 115 年度已列，民國 116 年起需要），逾時不影響既有年度；已放寬為 90 秒並記錄失敗的請求（PR #103），隨下次 NAS 升級實測。沿用同一條管線核實：NAS 能否連線與 robots、年度檔實際更新頻率（自 T-72 移入）。4 小時是最早嘗試時間、不是保證（SPEC 8.5）；實測若顯示來源長期落後，附證據上呈 L-A00（D2），不自行放寬 L-A02（D-097 同裁示第 4 點）：503 的主機已知（cdn），原因仍未查明；缺期由年度檔補回，不阻塞已驗證歷史。 | `data/`、`deploy/nas/` | NAS 至少一次由自動排程取得新期別；未取得者標 `STALE`、有限重試；記錄來源實際延遲；L-A07 | 12-29 13:15 後以 NAS 當時版本的區塊收集 |
| T-08 | M0 | P1 | D2 | L-A00 簽核 SPEC 八項與治理文件（CONSTITUTION 第 15 條 Owner 已確認，D-059，不再詢問） | L-A00 | WAIT | 依賴：無。條件：基本功能發布範圍 L-A00 [有條件接受](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8090902889)（D-092、D-093），不擋發布；項八（隨 T-31）、治理全文、憲章第 4 條後補，未完成。L-A00 已判定項一～七（[D-072](DECISION_LOG.md)：一、二、三、六、七 PASS；四、五有條件接受），不再重複送簽。剩項八（等 T-31）與治理文件全文核證。單一索引（[#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37) 第一節）。雲端實測在發布後（T-35、T-50），不是簽核前置 | Issue | 簽核留言 | 否（L-A00 直接留言簽核，通道 T-02 已核證） |
| T-35 | M7 | P0 | D0 | 正式發布雲端實測：APP 自私人庫實際載入資料、兩彩種選號、360px、手機、記憶體、冷啟動、更新結果（D-074）；通過才算正式交付 | L-A04、L-A08 | BLOCKED | 依賴：T-29。私人 APP 已建立、存取已由 Owner 確認；**歷史資料已載入**（Owner 實機：4,159 期，雲端同步 12-26 20:40；L-A00 轉述，L-A07 未核證）。免憑證方式尚未啟用、手機尚未驗收。原因：[12-27 手機實機](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8112897006)選號雙欄超出畫面、每台裝置要輸入讀取權杖與金鑰，不得 PASS；處理：直式觸控與 900px 以下單欄[已併](https://github.com/Wen-2027/LOTTO_STUDIO/pull/216)（超寬未重現），[已發布](https://github.com/Wen-2027/LOTTO_STUDIO/pull/219) `main`＝`becd0f1`（L-A07 發布稽核 PASS；雲端部署未驗），待 Owner 複驗；免逐裝置憑證方案重新檢視 D-097／D-101／Q-19（L-A04／A08）。解除：現行 APP 的手機驗收紀錄經 L-A07 核證。方案：沿用現行 APP。下一步：手機實機驗收在現行 APP 做；免憑證暫不啟用（Owner 12-26：不新增帳號，[步驟](deploy/cloud/README.md)留存）。基本功能範圍（D-092）：私人資料載入、撤權方式、資料日期／`STALE`／缺期顯示、選號（含一次雲端耗時檢查）、手機版；進階功能未核證者停用或限制。瀏覽器直讀（D-081）切換後停用，沿革與歷次證據見[前版本列](https://github.com/Wen-2027/LOTTO_STUDIO/blob/7e89abbf4e7c2df8a4e1e413fcb26f70fcf161c6/CHECKPOINT.md) | Issue | 只以真實資料驗收（D-086）。實測紀錄（公開處不得含真實號碼）：手機一鍵產號、放寬紀錄明示、資料健康頁的期別與資料檔 SHA-256 與 NAS `status` 相同 | 是：手機複驗（修正已發布） |
| T-86 | M7 | P2 | D1 | 購號紀錄（產生／實際購買分開）、核獎、App 內提示（SPEC 第 11 節；D-102、D-104） | L-A06、L-A08、L-A02 | BLOCKED | 依賴：T-85。原因：有開獎資料的核對待手機實機。解除：手機以真實資料核對經 L-A07 核證。金額類功能依 [D-104](DECISION_LOG.md) 雲端版不做（非阻塞未來候選）。方案：不含金額部分[已併](https://github.com/Wen-2027/LOTTO_STUDIO/pull/196)並發布 `main`（[發布稽核 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/197)，`a4fd931`；畫面註明未驗收）。下一步：Owner 手機核對與 T-35 一併做。工作 Issue [#195](https://github.com/Wen-2027/LOTTO_STUDIO/issues/195)。平台限制[已核證](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8108459392)（附條件；依 [Community Cloud 附約](https://streamlit.io/terms-of-use) Prohibition on Processing of Personal Information 段，私人 APP 同適用）：購號金額、預算、盈虧、個人中獎金額不在雲端 APP 的任何路徑處理，也不顯示由注數推算的金額；匯入不設金額欄並告知勿放金額。「是否實購」可推得花費，屬殘餘風險，**不得寫成已確認合規**；發布清單寫明、發布前重讀條款版次。可做：購號紀錄（號碼、期別、是否實購）、只顯示獎級名稱的核獎、App 內待核對提示（[L-A00 12-27](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8108358898)）。 | `ui/`、`domain/` | 不變量與驗證器測試、360px 截圖；L-A07 | 是：手機實機核對 |
| T-83 | M7 | P2 | D1 | 智慧選號與策略研究進化系統（SPEC 第 10 節；D-098、D-099） | L-A03、L-A05、L-A02、L-A06 | WAIT | 依賴：T-35。（啟用與真實資料驗收）[L-A00 12-27](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8108358898)：研究方法、精確基準、全歷史回測程式與策略設計可先準備施工，不等手機與免憑證部署；不阻塞接線；STOCK_FUND 優先。產品規格已定（D-099）；手動排除與基本核獎由 T-84、T-86 提供（D-102）；參數、計算方式、重複策略合併與效能由 L-A03、L-A05 自主定義。 提前子工作（父任務未完成）：研究方法設計見 [ARCHITECTURE](ARCHITECTURE.md) 第 6 節；排除規則（`backtest/exclusion.py`）、14 項條件（`backtest/condition_ratio.py`）的序貫檢定已寫，真實資料核對工具 `scripts/research_check.py` **未以真實資料執行**；6.8、狀態增量與研究介面已部分施工（下列子項），均未啟用、未以真實資料驗證。**下一批子項（依序，一條主要施工線；[D-104](DECISION_LOG.md)）**：① 6.8 併用與固定順序放寬、多注聯集機率（[已併](https://github.com/Wen-2027/LOTTO_STUDIO/pull/206)）② 6.7 其餘指標與 6.9 `never_seen`（增量另見 ⑤；[已併](https://github.com/Wen-2027/LOTTO_STUDIO/pull/207)，真實資料未執行）③ 研究介面（`ui/research_view.py`，`LOTTO_RESEARCH=1` 才顯示；[已併](https://github.com/Wen-2027/LOTTO_STUDIO/pull/208)，未啟用、有資料畫面與實機未驗；條件式評級未上畫面；可偵測效果等稽核修正[已併](https://github.com/Wen-2027/LOTTO_STUDIO/pull/209)）④ S07／S09 擴充指標（`backtest/features.py`，[已併](https://github.com/Wen-2027/LOTTO_STUDIO/pull/210)；未上畫面，指定尾數排除未施工）⑤ 排除規則狀態增量（`backtest/incremental.py`，[已併](https://github.com/Wen-2027/LOTTO_STUDIO/pull/211)；[L-A07 更正](https://github.com/Wen-2027/LOTTO_STUDIO/pull/207#issuecomment-8111008001)；跨工作階段持久化與條件式增量未施工：原始需求第 7 點僅部分達成；[L-A00 D2 裁定甲](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8112688845)：需求保留、未完成不得標 DONE、未核證研究不啟用，先以真實資料量冷啟動／全量／增量耗時與等價，不依電腦端 5 秒自動縮需求）。各項完成條件：純函式與不造開獎資料的精確測試、依歷史部分併入 `scripts/research_check.py`、L-A07 核證；實際施工狀態見「施工中紀錄」。電腦端核對區塊已由 [L-A07 定版](https://github.com/Wen-2027/LOTTO_STUDIO/pull/213#issuecomment-8111369586)；Owner 12-27 執行 `--slow` [未完成](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8115265340)（耗時過長、無結果，非 PASS 亦非 FAIL；不要求重跑）。剩餘子項與依賴：核對工具分段、進度、續跑[已併](https://github.com/Wen-2027/LOTTO_STUDIO/pull/217)（新交付區塊待 L-A07 核證，真實資料未執行）；條件式評級上畫面（雲端耗時量測）；跨工作階段持久化與條件式增量（真實耗時）；參數推薦、重新驗證、多策略比較（真實核對結果）；智慧選號與指定尾數排除（基本功能上線）。 | `backtest/`、`engine/` | [需求原文與精確基準](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8092000585)；L-A07 獨立核證 | 否 |
| T-50 | M7 | P1 | D0 | 雲端引擎耗時與併發容量（正式發布驗收）；含 D-046 兩項限制複查與歷史型條件併用（T-84） | L-A05 | WAIT | 依賴：T-35。（雲端耗時、併發、記憶體）可先做（[L-A00 12-27](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8108358898)）：D-046 兩項限制的靜態複查、可在 Owner 電腦以真實資料執行的計時工具；未實測不算通過。（雲端量測需真實資料已接上）電腦端計時工具 `scripts/timing_check.py` 的量測區塊已由 [L-A07 定版](https://github.com/Wen-2027/LOTTO_STUDIO/pull/203#issuecomment-8109844951)並交 Owner，尚未回報。靜態複查：讓路上限 200 萬列低於大樂透預設的通過組合數約 410 萬，長搜尋期間其他請求要等它結束；時間護欄依牆鐘，慢機器同種子的放寬結果可能不同。引擎未改。D-092：後補，不擋基本功能發布；首次選號耗時併 T-35。 | `engine/` | [#140](https://github.com/Wen-2027/LOTTO_STUDIO/pull/140) 已併，其量測與等價測試用虛構歷史，須以真實資料重新核證；雲端量測；實測前不得標記正式驗收通過（D-047）；選號與回測正確性已有[實機重查](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8090715108)（待 L-A07），耗時仍未驗；P m=6 本機最慢 25.1 秒，須實測 30 秒預算 | 否 |
| T-58 | M7 | P1 | D0 | 雲端部署回滾、回復與休眠喚醒驗證（正式發布驗收） | L-A08 | WAIT | 依賴：T-35。（需新部署上線與 Owner 裝置）D-093：上線後補驗；回復方式：停用 APP；現行方式另刪讀取權杖，D-097 啟用後為 `publish-off` 並刪部署庫。 | Issue | APP 端回滾（`main` 回復後重新部署）與休眠喚醒實測紀錄；NAS 端回復演練已實機通過，不重做（部署回滾依 [裁示](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8087183790) 納入） | 否 |
| T-79 | M7 | P1 | D0 | 正式版操作文件（D-057 第九節結案條件） | L-A01 | WAIT | 依賴：T-35。（畫面定稿）可先做（[L-A00 12-27](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8108358898)）：已定案功能的操作文件，最終畫面後補。使用說明已補「我的購號」與資料健康（[#201](https://github.com/Wen-2027/LOTTO_STUDIO/pull/201)）。 | `deploy/`、根目錄文件 | L-A07 | 否 |
| T-80 | M7 | P1 | D2 | 部署後 L-A00 最終驗收與結案、凍結任務池（D-057 第九節） | L-A00、L-A04 | WAIT | 依賴：T-31、T-35、T-50、T-58、T-79。 | Issue、CHECKPOINT | L-A00 驗收紀錄 | 否 |
| T-37 | M2 | P4 | D0 | 威力彩 113～116 年歷史日程官方核實（不擋例行排程，D-049）（非阻塞發布，D-062） | L-A02 | BLOCKED | 依賴：無。原因：缺歷年加開、停開、延期的官方公告。解除：取得並核對官方公告。方案：維持 `GAP_UNVERIFIED` 與佐證接合標示，不阻塞發布（D-062）。下一步：無主動工作；出現官方來源時由 L-A02 核對。背景：T-52 的規則說明載明 113/1/1 起威力彩週一、四開獎（例行星期的官方書面規則）；D-052 佐證接合不登錄為已核實（T-76）；首期 `GAP_UNVERIFIED` 依 D-055 維持、不傳 `first_period` | `data/`、`scripts/`、`ui/` | 出處與測試；固定設定不得登錄為已核實 | 否 |
| T-56 | M6 | P4 | D0 | 開獎時間官方出處核實（不擋例行排程，D-049）（非阻塞發布，D-062） | L-A08 | BLOCKED | 依賴：無。原因：沒有載明開獎時刻的官方原文。解除：讀到官方原文。方案：排程採 Owner 固定設定（D-049），不再詢問 Owner。下一步：無主動工作，不阻塞發布（D-062）。背景：T-52 的規則說明第 1～8 頁只載 20:00 截止銷售，沒有開獎時刻 | Issue | 出處與核實日 | 否 |
| T-44 | M2 | P4 | D0 | 第二合法來源交叉核對（Q11） | L-A02 | WAIT | 依賴：無。條件：出現第二個已確認權利的來源 | `data/` | 衝突隔離測試 | 否 |
| T-63 | M8 | P4 | D0 | 117 年起開獎日程 | L-A02 | WAIT | 依賴：無。條件：官方公告發布 | `data/schedule.py` | 出處與測試 | 否 |

## 候選清單（不阻礙正式版，不佔任務號；[D-056](DECISION_LOG.md)）
- `tools/status.py` 的稽核結論限定留言來源 App 為 `claude`（[T-02 稽核 P3](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8110287134)；L-A00 通道同以 Owner 帳號寫入）。
- 介面小修（#120 稽核 P3；下次改介面時處理）：熱力圖註明顏色只表示本圖內相對高低、注數很多時的「實際值」欄過長、S05 比例選項與上傳鈕低於 44px（主按鈕已於 [#135](https://github.com/Wen-2027/LOTTO_STUDIO/pull/135) 修正）。
- 正式版後改善，不阻塞 v1.0（其中自動對獎已併入 T-83，D-098）（[裁示](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8087183790)）：自動核獎通知（App 內提示併入 T-86）；預算與金額統計（雲端版不做，D-104；非阻塞未來候選）。
- 已併入 T-83（D-098、D-099），原紀錄：全歷史滾動回測與策略規則淘汰；先由 L-A03 研究樣本外評估、隨機基準、過度擬合防護與客觀淘汰準則；不得以歷史命中差異宣稱提高中獎率。

## 施工中紀錄
由 [`tools/status.py`](tools/status.py) 依 GitHub 上的 `CLAIM`／`RELEASE`、鎖、開啟中 PR、CI 與稽核留言產生（[D-083](DECISION_LOG.md)）；未列者無有效租約。`WAIT`、`BLOCKED` 任務的租約只做不受阻的提前子工作，完成不等於父任務 `DONE`。`MERGE_READY`＝已可併入，不計待審。

<!-- 以下由 tools/status.py 產生，不手改 -->
產生時的 `next`：`f99eda4544467eaa85f0590558867ca0d06416f1`。

| ID | 代次 | 租約到期（UTC） | 施工者 |
|---|---|---|---|

| 待審與待整合 | 任務 | 稽核分級 | 狀態 | 送審（UTC） | 退修 |
|---|---|---|---|---|---|
<!-- 產生結束 -->

## 已完成（保留證據，不重做）
逐項驗收連結見[前版本表](https://github.com/Wen-2027/LOTTO_STUDIO/blob/4719b6ae78ca0b4448ef1d0bf3c240b132a9a0bc/CHECKPOINT.md)；T-27 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/35#issuecomment-8028226254)；T-26、T-28 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/38#issuecomment-8032461852)；T-23、T-30、T-34、T-36 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/48#issuecomment-8032795988)；T-39 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/51#issuecomment-8033145895)；T-33、T-61、T-65 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/52#issuecomment-8033379785)；T-18 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/55#issuecomment-8033636685)；T-45、T-62 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/57#issuecomment-8034119262)；T-32、T-66 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/58#issuecomment-8034536948)；T-40、T-67、T-69 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/61#issuecomment-8035097962)（NAS 未上機）；T-46、T-51、T-55、T-64 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/62#issuecomment-8035862810)（真實資料未驗）；T-54、T-70 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/64#issuecomment-8036128743)（Windows 已由 Owner 實跑；NAS 實機未驗）；T-71 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/66#issuecomment-8038196524)（低速僅模擬，D-046）。T-05 併入 T-10。T-72 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/98#issuecomment-8060242565)（限制：NAS 連線與更新頻率未驗，併入 T-31；[結論](https://github.com/Wen-2027/LOTTO_STUDIO/issues/63#issuecomment-8059630504)）。T-10、T-38、T-47、T-48、T-53 [真實資料稽核](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8058060501)（L 115 年、P 114～115 年獎級檢定待 T-52）；T-43 [授權](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8055839858)、[E-4](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8056530499)（評等「部分」，不授權傳輸）；T-76 [PR #81](https://github.com/Wen-2027/LOTTO_STUDIO/pull/81)；T-77、T-82 [PR #87](https://github.com/Wen-2027/LOTTO_STUDIO/pull/87)；T-78 [PR #84](https://github.com/Wen-2027/LOTTO_STUDIO/pull/84)。

| M | 任務 |
|---|---|
| M0 | T-01、T-02、T-04、T-09、T-14、T-15、T-19、T-33、T-34 |
| M7（提前完成） | T-03、T-78、T-82、T-62、T-75 |
| M7 | T-29、T-59、T-60、T-84、T-85 |
| M1 | T-71、T-66、T-07、T-11、T-12、T-13、T-16、T-17、T-20、T-21、T-24、T-25、T-26、T-27、T-28、T-61 |
| M3、M5 | T-52、T-47、T-53、T-54、T-46、T-51、T-55、T-45、T-23、T-30、T-65 |
| M4 | T-48 |
| M8 | T-64 |
| M2 | T-42、T-41、T-72、T-10、T-38、T-43、T-76、T-73、T-70、T-40、T-67、T-69、T-32、T-06、T-18、T-22、T-36、T-39 |
| M6 | T-81、T-77、T-74、T-57 |
| 併入或取消 | T-05、T-49、T-68 |

T-02（2026-12-27）：L-A00 直接寫入 Issue #1 成立，[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8110287134)；`[L-A00]` 標記不是身分驗證，D3 授權仍須 Owner 本人明示。
T-59、T-60（2026-12-26，D-093 精簡範圍）：[L-A07 首次發布稽核 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/164#issuecomment-8090960612)（PR 163、164 併入 `next`），[PR 165](https://github.com/Wen-2027/LOTTO_STUDIO/pull/165) 併入 `main`＝`3cd1fcb`，樹與受審版本相同。完整發布清單的其餘項上線後補；正式網址隨 T-29。

T-84（2026-12-26）：必選／排除號、策略預設、三層介面。L-A07 PASS：[引擎](https://github.com/Wen-2027/LOTTO_STUDIO/pull/180#issuecomment-8094796004)、[介面](https://github.com/Wen-2027/LOTTO_STUDIO/pull/181#issuecomment-8095373326)（[360px 三層無水平捲動](https://github.com/Wen-2027/LOTTO_STUDIO/pull/181#issuecomment-8095002745)）；[PR 184](https://github.com/Wen-2027/LOTTO_STUDIO/pull/184) 發布 `main`＝`678c587`。未驗（歸 T-35、T-50）：有真實資料時的畫面、手機實機、雲端耗時、歷史型條件併用；舊介面檢查 6 項改列未驗。
T-85（2026-12-26）：逐注解釋；無解診斷與設定下載／匯入／重置沿用既有。[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/189#issuecomment-8096384470)；360px 由施工者量測；[發布稽核 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/192#issuecomment-8096723241)，`main`＝`19951fd795fff9f24d2570fcefd0f13344142a95`（前版 `678c587`）。

T-29（2026-12-26）：[Owner 實機確認](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8091613010)正式 APP 已建立、設為私人、他人無法使用；**L-A07 未獨立核證**，依 Owner 指示不再重測。網址不入庫。平台 XSRF／錯誤詳情覆蓋未驗（隨 T-35）。

T-41 實機安裝 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8062873530)（2026-12-25；部署版本 `a0283d9`，續工 [PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/102#issuecomment-8062795297)）。證據為 Owner 彙整回報，非逐字輸出；**當時實機 `rollback` 未演練**（原驗收限制保留）；2026-12-26 已以 `aa02f2c`↔`a0283d9` 實機回復演練通過（[L-A07](https://github.com/Wen-2027/LOTTO_STUDIO/issues/90#issuecomment-8085856336)，依轉述，見上方 T-81 段）。原升級時實測的要求已完成；升級前該版 `verify`／`rollback` 須補 `PATH`（[README](deploy/nas/README.md)）。

T-81 第一階段 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/90#issuecomment-8085856336)（2026-12-26，依 L-A00 彙整之轉述；`aa02f2c`、第 3 版資料包）：補驗與回復演練、加密發布、以唯讀權杖取回並與 NAS 逐位元組相同。**結案不代表**第 4 版資料包、每日來源、一鍵包、APP 載入、Streamlit 第二階段，以上皆未驗，由 T-31、T-35 承接。核證限 `aa02f2c` 與現有權杖，改版或權限變更須重核（[D-068](DECISION_LOG.md) 第 9 點）；權杖永久，洩漏、異常存取或權限變更即更換（[D-076](DECISION_LOG.md)）；原始 ZIP、CSV、完整原始文件不得上傳。來源使用條件兩階段的[判定](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8065457168)**不是第三方授權**。 上述限 `aa02f2c` 第 3 版；後續 `befb076` 第 4 版實機傳輸另經 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8087843199)（每日資料列尚未實傳）。

T-57 每日健康監看 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8088797758)（2026-12-26；[任務指令原文](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8088775468)、08:00 自行啟動且結束碼 1、更新紀錄）。**保留限度**：08:00 輸出未留存（結束碼 1 出自資料問題是高度可信推論）；NAS 上「正常回 0」尚未發生；報告的 `監看 no_task` 為解析問題，下次換版才驗；電子郵件 Owner 取消（D-073），不是 PASS；相關程式測試部分屬 D-089 未驗清冊，本判定不涵蓋。

T-42 [L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8085856501)（2026-12-26，依轉述）：兩個觀測檔（開獎事實）有三份：NAS、Owner 電腦、私人 GitHub 加密庫（異地），就**這兩檔**符合 3-2-1。20 個原始年度檔與快照其餘內容只有 NAS 與電腦兩份、同地，沒有異地份，**不得稱整體 3-2-1**。異地份須有金鑰才能解開。②只證明資料檔可取回還原，不是重建 NAS。備份保護時段的實機等待、電腦未開機的補跑未驗。兩項的施工經過與歷次證據見[結案前版本表](https://github.com/Wen-2027/LOTTO_STUDIO/blob/66ac8c1336cfe191d71a0ebda3e4586ede74591e/CHECKPOINT.md)。

T-52 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/109#issuecomment-8066694655)（含以官方 PDF 逐格核對，SHA-256 `9618d8805bd8021fba687f7b7874685e8fdb5af9994dd4476c525dbce1c768b6`，原檔不入庫）。未驗：113/1/1 之後有無獎級變更公告（發布前重查，T-59）；真實資料回測尚未含 113 年起獎級檢定（下次 Owner 端回測一併取得）。

T-03 分支保護：Owner 2026-12-25 設定，API 核對兩分支皆 active、無可略過者（[證據](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37#issuecomment-8067794930)）；未以破壞性操作實測阻擋效果。[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37#issuecomment-8067938757)。

**已知缺失**：#109 併入當時不合規（核心主張「與官方 PDF 一致」未驗，L-A07 誤判 PASS 加註、L-A04 明知未驗仍併入；12 分鐘後補核 0 不符）。[L-A07 判定](https://github.com/Wen-2027/LOTTO_STUDIO/pull/109#issuecomment-8066815884)：不回退，列入發布稽核已知事項；不得寫成併入前已通過。T-42 g3、T-52 g2 施工時漏發 `CLAIM`；T-08 g2 的第一項修正早於 `CLAIM`。**發布稽核缺漏（2026-12-26）**：#167～#179、#184 併入 `main` 無 L-A07 發布稽核與 L-A00 核准（G-REL；D-093 例外僅首次），責任在 L-A04；[已上呈 L-A00](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8095800885)，已裁示採常設授權（[D-103](DECISION_LOG.md)），[集中補稽核 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/pull/184#issuecomment-8096252887)，`main` 暫停解除。

T-75 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/78#issuecomment-8055080827)（併入 `next` 7b2b94c，[PR #78](https://github.com/Wen-2027/LOTTO_STUDIO/pull/78)）。

## 自主續工
每 4 小時排程（D-092 降速）＋事件喚醒（GOVERNANCE 6.1）；兩者都先讀 Issue #1 的 L-A00 直接留言（Issue 留言不即時喚醒，[D-104](DECISION_LOG.md)）。實測證據、未驗項與巡檢紀錄見 [#40](https://github.com/Wen-2027/LOTTO_STUDIO/issues/40)。環境重啟（磁碟保留）後由 Owner 訊息或[排程](https://github.com/Wen-2027/LOTTO_STUDIO/issues/40#issuecomment-8061174984)喚醒接續、對話壓縮後接續，已有自然證據，**不等於完全自主恢復**；容器回收後重新複製、帳號額度中斷、他人逾期租約接手未實測。
