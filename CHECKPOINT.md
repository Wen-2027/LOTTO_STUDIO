# CHECKPOINT｜唯一交接入口

更新：2026-12-25 UTC。階段：**M2 資料＋M3～M5 真實資料驗收**（[BLUEPRINT](BLUEPRINT.md)；[D-041](DECISION_LOG.md)：不公開部署）。部署 0。下一交付：Owner 執行一次[補測](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8056220628)（T-76 已併入）（#87 已併入） → 合格 L-A07 複核兩份彙總（T-10、T-38、T-47、T-53）。並行：T-43 之 E-4 核證、NAS 實機準備（T-41）。正式版關鍵路徑見 Issue #1 最新回報。目標日 2027-01-08（非期限，D-051）。

## 基準
[SPEC](SPEC.md) v1.3 施工基準。`main`＝7667446。最新 SHA 以 git 為準。

## 資料現況
工程容器不保存真實開獎資料（D-044 乙）。Owner 2026-12-25 於私人 Windows 電腦以固定版本 df3ffcc 驗收 20 個年度檔（96～115），回傳彙總 SHA-256 `717f5ef012181d13e432622bc63c56d3c5a066fb0e016aeeb19274ba24c7a515`，僅經[施工方自查](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8054331668)，**尚未經合格 L-A07 稽核**；授權未完全核實（D-031）。20 個上傳原檔為平台唯讀、刪不掉，工程端不讀取。

| 彩種 | 期數 | 最早～最新 | 已驗證區段 |
|---|---|---|---|
| 大樂透 | 2,191 | 2007-01-02～2026-11-27 | 096～115 一段 |
| 威力彩 | 1,968 | 2008-01-24～2026-11-30 | 097～112（1,663 期）；113、114、115 各自一段（年界未核實，T-37） |

缺期、隔離、完整性錯誤皆 0。G-DATA（SPEC 8.3）自查：大樂透一段與威力彩四段逐段符合（期別唯一、號碼合法、缺期 0、單一官方來源、D-031 使用與保存、雜湊清單），合計 4,159 期；**待 L-A07 明文判定**。兩款皆 `STALE`（資料止於 11 月底）與 `GAP_UNVERIFIED`（大樂透 096 年以前無資料；驗收工具與 App 也未傳入 `first_period`（T-37）；威力彩另有年界）。資料集 72921 網頁標示不定期更新；下載主機 `robots.txt` 於工程環境仍 503（2026-12-25）。

## 任務池（唯一）
任務 T-01～T-82 共 82 號（T-05、T-68 併入、T-49 依 D-043 取消，有效 79；T-78～T-82 依 D-057 准入條件新增；T-73、T-74 為 D-048 新增，T-75 依 D-051，T-76 依 D-052，T-77 依 D-055 拆出）：DONE 51、LEASED 0、REVIEW 5、READY 0、WAIT 14、BLOCKED 9。管理欄位定義見 [GOVERNANCE](GOVERNANCE.md) 6.1。問題與決策登錄：[#77](https://github.com/Wen-2027/LOTTO_STUDIO/issues/77)。

| ID | M | P | D | 任務 | 角色 | 狀態 | 依賴／解除條件 | 可寫範圍 | 驗收／證據 | Owner 行動 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-10 | M2 | P0 | D0 | 歷史資料取得（D-027、D-031） | L-A02 | REVIEW | Owner 已匯入 20 檔並回傳報告；待合格 L-A07 複核 | `data/`、`scripts/` | 年度、筆數、授權依據、缺期；L-A07 | 是：執行一次[補測](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8056220628)，兩份彙總附給 L-A07 |
| T-38 | M2 | P0 | D0 | 首批真實資料解析、欄位對應、健康報告 | L-A02 | REVIEW | 同上；L-A07 需逐區段判定 G-DATA | `data/` | G-DATA（SPEC 8.3）；L-A07 | 是：執行一次[補測](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8056220628)，兩份彙總附給 L-A07 |
| T-47 | M3 | P2 | D0 | 以真實資料驗收統計與均勻性檢定 | L-A03 | REVIEW | 待合格 L-A07 複核；威力彩接合後之統計待 Owner 補測 | `tests/`、`scripts/` | 均勻性、交叉核對、特別號比率；L-A07 | 是：執行一次[補測](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8056220628)，兩份彙總附給 L-A07 |
| T-53 | M5 | P2 | D0 | 真實走步回測與報告 | L-A03 | REVIEW | 待合格 L-A07 複核；威力彩接合後之回測待 Owner 補測；大樂透獎級待 T-52 | `scripts/` | 洩漏、重現、隨機對照；L-A07 | 是：執行一次[補測](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8056220628)，兩份彙總附給 L-A07 |
| T-08 | M0 | P1 | D3 | L-A00 驗收 SPEC 八項與治理文件（CONSTITUTION 第 15 條 Owner 已確認，D-059） | L-A00、Owner | BLOCKED | 解除：正式簽核留言；證據包 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37) | Issue | 簽核留言 | 是：正式簽核 |
| T-02 | M0 | P4 | D2 | L-A00 GitHub 雙向通訊核證 | L-A00 | BLOCKED | 不阻塞產品交付，暫維持 Owner 轉達（D-061）；解除：L-A00 以 GitHub 回覆 | Issue | 回覆含讀到的 SHA | 否 |
| T-29 | M7 | P1 | D3 | 建立 Streamlit 正式 APP（步驟 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37)） | Owner | WAIT | T-60（發布版本進 `main` 後才通知 Owner） | Streamlit 帳號 | 公開網址 | 是：建立 APP（版本進 `main` 後） |
| T-35 | M7 | P0 | D0 | 正式發布雲端實測：兩彩種選號、360px、手機、記憶體、冷啟動；通過才算正式交付 | L-A04、L-A08 | WAIT | T-29 | Issue | 實測紀錄與截圖 | 否 |
| T-72 | M2 | P0 | D3 | 國庫署官方 Open API 研究（L-A00 優先；[#63](https://github.com/Wen-2027/LOTTO_STUDIO/issues/63)） | L-A02 | BLOCKED | 解除：Owner 以瀏覽器取得規格 JSON（gaze 連線被重置）；72921 只給年度 ZIP 連結 | Issue | 實際連線證據；L-A07 | 是：以瀏覽器取得規格 JSON |
| T-43 | M2 | P0 | D0 | 政府開放資料授權適用性核證；E-4 雲端相容性：純開獎事實欄位、公開授權範圍、Streamlit 條款（D-058、D-061） | L-A02、L-A04 | REVIEW | 授權適用性[L-A07 PASS](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8055839858)（評等「部分」）；E-4 [核證 v2](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8056214008)待 L-A07 複審（[前次 FAIL](https://github.com/Wen-2027/LOTTO_STUDIO/issues/3#issuecomment-8056329497)；[G-1](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8056447529)）：「無具體衝突」只繫於「逐期事實非著作」之推論 | Issue | 公開授權核證證據；L-A07 獨立稽核（不以書面回覆為必要） | 否 |
| T-37 | M2 | P2 | D0 | 威力彩 113～116 年歷史日程官方核實（不擋例行排程，D-049） | L-A02 | BLOCKED | 官方公告仍待取得（解除條件）；D-052 佐證接合不登錄為已核實（T-76）；首期 `GAP_UNVERIFIED` 依 D-055 維持、不傳 `first_period` | `data/`、`scripts/`、`ui/` | 出處與測試；固定設定不得登錄為已核實 | 否 |
| T-41 | M2 | P2 | D3 | 私人永久儲存部署（建議 NAS） | L-A02、Owner | BLOCKED | 解除：Owner 授權上機並提供 NAS 型號、DSM、Container Manager、空間、STOCK_FUND 時段、USB（NAS 角色依 D-051）；上機前須完成 T-77 | 部署腳本 | 不開入站埠、隔離 STOCK_FUND | 是：提供 NAS 資訊與上機許可 |
| T-42 | M2 | P3 | D0 | 備份 3-2-1 與還原演練 | L-A02 | WAIT | T-41 | 部署腳本 | 一次成功還原紀錄 | 否 |
| T-44 | M2 | P4 | D0 | 第二合法來源交叉核對（Q11） | L-A02 | WAIT | 出現第二個已確認權利的來源 | `data/` | 衝突隔離測試 | 否 |
| T-48 | M4 | P2 | D0 | S06、S07、S13 啟用；真實歷史可行性與預設值 | L-A05 | WAIT | 年界已裁示（D-052）；T-76 已併入；待 Owner 執行一次最小補測（威力彩）並經 L-A07 | `engine/`、`ui/`、`scripts/` | SPEC 1.4 實測表；L-A07 | 是：執行一次[補測](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8056220628)，兩份彙總附給 L-A07 |
| T-50 | M7 | P3 | D0 | 雲端引擎耗時與併發容量（正式發布驗收）；含 D-046 兩項限制複查 | L-A05 | WAIT | T-29 | `engine/` | 雲端量測；實測前不得標記正式驗收通過（D-047） | 否 |
| T-52 | M5 | P2 | D3 | 113 年起獎級規則原文與版本化（併入 T-68 之 Owner 手動事項） | L-A08 | BLOCKED | 解除：Owner 手動下載規則原文（來源禁自動取得）；2026-12-25 重查：現行頁獎級同已核實版，適用起期未證實 | `domain/prizes.py` | 官方出處；交付紀錄含 SHA-256（清單 [#56](https://github.com/Wen-2027/LOTTO_STUDIO/issues/56)，原 T-68）；L-A07 | 是：下載獎級規則原文 |
| T-56 | M6 | P1 | D0 | 開獎時間官方出處核實（不擋例行排程，D-049） | L-A08 | BLOCKED | 解除：讀到官方原文；排程採 Owner 固定設定，不再詢問 Owner | Issue | 出處與核實日 | 否 |
| T-31 | M6 | P2 | D0 | 開獎後 4 小時自動更新（D-035、D-049，SPEC 8.5） | L-A02 | WAIT | NAS 排程已併入（#71）；解除：T-38、NAS 實機（T-41）、能及時取得最新期的合法來源；雲端另待 T-43 之 E-4 核證與傳輸授權；4 小時取得最新期之時效未驗（D-031 私人下載、遵守 robots） | `data/`、`deploy/nas/` | L-A07 | 否 |
| T-57 | M6 | P3 | D0 | 更新失敗通知與 STALE 監看 | L-A02 | WAIT | 監看指令已併入（#71）；解除：NAS 實機（T-41）驗收通知 | `data/` | 虛構失敗情境測試；L-A07；實機通知未驗 | 否 |
| T-58 | M7 | P3 | D0 | 雲端部署回復與休眠喚醒驗證（正式發布驗收） | L-A08 | WAIT | T-29 | Issue | 實測紀錄 | 否 |
| T-60 | M7 | P0 | D2 | 併入 `main`（正式版本） | L-A04 | WAIT | T-59、L-A00 驗收 | `main` | 正式網址與回復點 | 否 |
| T-03 | M7 | P1 | D3 | `main`／`next` 分支保護 | Owner | BLOCKED | 解除：Owner 設定（步驟 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37)） | GitHub 設定 | API 顯示 protected | 是：設定分支保護 |
| T-59 | M7 | P1 | D2 | G-REL 發布清單與發布稽核 | L-A04、L-A07 | WAIT | T-03、T-08、M1～M6 全部（T-44、T-72 除外）、T-75（已完成）、T-82（已完成）；T-37、T-56 是否改為非阻塞待 [E-5](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8056332315)（D2） | Issue | PASS | 否 |
| T-76 | M2 | P0 | D0 | 威力彩佐證接合（非官方核實）、最小補測指令、畫面標示（[工作 Issue](https://github.com/Wen-2027/LOTTO_STUDIO/issues/76)，D-052） | L-A02、L-A03、L-A05 | DONE | [PR #81](https://github.com/Wen-2027/LOTTO_STUDIO/pull/81) L-A07 PASS、併入 `next` 759b130 | `data/`、`scripts/`、`ui/`、`tests/` | SPEC 8.2；L-A07 | 否 |
| T-77 | M6 | P2 | D0 | NAS 更新器：遭 403 後停止當期重試；超過一天的 Retry-After 須遵守（[#70 P3](https://github.com/Wen-2027/LOTTO_STUDIO/pull/70#issuecomment-8053352255)，自 T-41 拆出）（[工作 Issue](https://github.com/Wen-2027/LOTTO_STUDIO/issues/82)） | L-A02 | DONE | [PR #87](https://github.com/Wen-2027/LOTTO_STUDIO/pull/87) L-A07 PASS、併入 `next`；401／451 比照 403 隨後續 PR（P3-4） | `deploy/nas/`、`data/`、`tests/` | 虛構 403／429 情境；L-A07 | 否 |
| T-78 | M7 | P1 | D0 | 雲端接線前安全必辦：傳輸邊界權利檢查、拒絕舊資料包、登入限時 12 小時（[工作 Issue](https://github.com/Wen-2027/LOTTO_STUDIO/issues/83)；[#78 P3](https://github.com/Wen-2027/LOTTO_STUDIO/pull/78#issuecomment-8055080827)） | L-A02 | DONE | [PR #84](https://github.com/Wen-2027/LOTTO_STUDIO/pull/84) L-A07 PASS、併入 `next` | `data/`、`ui/`、`tests/` | 虛構資料測試；L-A07 | 否 |
| T-79 | M7 | P1 | D0 | 正式版操作文件（D-057 第九節結案條件） | L-A01 | WAIT | T-35（依正式畫面定稿） | `deploy/`、根目錄文件 | L-A07 | 否 |
| T-80 | M7 | P1 | D2 | 部署後 L-A00 最終驗收與結案、凍結任務池（D-057 第九節） | L-A00、L-A04 | WAIT | T-31、T-35、T-50、T-58、T-79 | Issue、CHECKPOINT | L-A00 驗收紀錄 | 否 |
| T-81 | M6 | P0 | D3 | 雲端讀取接線：遠端儲存端、App 載入加密資料包、登入閘門接入（D-051；SPEC 8.5） | L-A02、L-A06 | BLOCKED | 解除：E-2（儲存端與 D-042，D2）、T-43 之 E-4 相容性核證經 L-A07（[D-061](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8056118707)）、Owner 帳號／金鑰／傳輸授權（D3） | `data/`、`ui/`、`scripts/`、`tests/` | 虛構資料端到端測試；L-A07；遠端儲存端拒原始位元組、讀取端傳 `not_before` 並拒超前時間（[#84 稽核 P3](https://github.com/Wen-2027/LOTTO_STUDIO/pull/84#issuecomment-8055771473)）；資料包須帶 manifest（來源網址、SHA-256、取得時間）供雲端顯名；平台密鑰唯一、複雜、至多 90 天更換 | 是：建立儲存庫與金鑰、授權傳輸 |
| T-82 | M7 | P0 | D0 | 開放資料顯名聲明補齊（[工作 Issue](https://github.com/Wen-2027/LOTTO_STUDIO/issues/85)；D-058 第四節） | L-A06 | DONE | [PR #87](https://github.com/Wen-2027/LOTTO_STUDIO/pull/87) L-A07 PASS、併入 `next`；詮釋資料日期隨後續 PR（P3-5） | `ui/`、`tests/` | 各頁顯名欄位測試；L-A07 | 否 |
| T-63 | M8 | P2 | D0 | 117 年起開獎日程 | L-A02 | WAIT | 官方公告發布 | `data/schedule.py` | 出處與測試 | 否 |

## 候選清單（不阻礙正式版，不佔任務號；[D-056](DECISION_LOG.md)）
- `authlib` 改用 `httpx2`（#78 稽核 P3-5；相依升級時處理）。

## 施工中紀錄
未列者無有效租約、修復 0；已完成任務之 `claude/lock-*` 可依 GOVERNANCE 第 5 節清理，是否持有以本表為準。心跳以可觀察進展為準（GOVERNANCE 6.1）。

| ID | 鎖／代次 | 租約到期（UTC） | 心跳 | 修復 |
|---|---|---|---|---|

## 已完成（保留證據，不重做）
逐項驗收連結見[前版本表](https://github.com/Wen-2027/LOTTO_STUDIO/blob/4719b6ae78ca0b4448ef1d0bf3c240b132a9a0bc/CHECKPOINT.md)；T-27 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/35#issuecomment-8028226254)；T-26、T-28 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/38#issuecomment-8032461852)；T-23、T-30、T-34、T-36 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/48#issuecomment-8032795988)；T-39 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/51#issuecomment-8033145895)；T-33、T-61、T-65 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/52#issuecomment-8033379785)；T-18 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/55#issuecomment-8033636685)；T-45、T-62 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/57#issuecomment-8034119262)；T-32、T-66 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/58#issuecomment-8034536948)；T-40、T-67、T-69 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/61#issuecomment-8035097962)（NAS 未上機）；T-46、T-51、T-55、T-64 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/62#issuecomment-8035862810)（真實資料未驗）；T-54、T-70 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/64#issuecomment-8036128743)（Windows 已由 Owner 實跑；NAS 實機未驗）；T-71 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/66#issuecomment-8038196524)（低速僅模擬，D-046）。T-05 併入 T-10。

| M | 任務 |
|---|---|
| M0 | T-01、T-04、T-09、T-14、T-15、T-19、T-33、T-34 |
| M7（提前完成） | T-62、T-75 |
| M1 | T-71、T-66、T-07、T-11、T-12、T-13、T-16、T-17、T-20、T-21、T-24、T-25、T-26、T-27、T-28、T-61 |
| M3、M5 | T-54、T-46、T-51、T-55、T-45、T-23、T-30、T-65 |
| M8 | T-64 |
| M2 | T-73、T-70、T-40、T-67、T-69、T-32、T-06、T-18、T-22、T-36、T-39 |
| M6 | T-74 |

T-75 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/78#issuecomment-8055080827)（併入 `next` 7b2b94c，[PR #78](https://github.com/Wen-2027/LOTTO_STUDIO/pull/78)）。

## 發布前置（只擋進 `main`，D-021）
T-08、T-03，另見 T-59。

## 自主續工
每小時排程＋事件喚醒（GOVERNANCE 6.1）。實測證據、未驗項與巡檢紀錄見 [#40](https://github.com/Wen-2027/LOTTO_STUDIO/issues/40)。帳號額度中斷後的自動恢復未實測。
