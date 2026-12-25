# CHECKPOINT｜唯一交接入口

更新：2026-12-25 UTC。階段：**M2 資料＋M3～M5 真實資料驗收**（[BLUEPRINT](BLUEPRINT.md)；[D-041](DECISION_LOG.md)：不公開部署）。部署 0。下一交付：授權詢問寄出（T-43，正式版關鍵路徑）、威力彩年界裁示（T-37）。目標日 2027-01-08（非期限，[D-051](DECISION_LOG.md)：維持雲端正式版，不分軌）。工程平行：最新資料來源查證、雲端安全連線設計、驗收工具補測最新區段（T-48）。

## 基準
[SPEC](SPEC.md) v1.3 施工基準。`main`＝7667446。最新 SHA 以 git 為準。

## 資料現況
工程容器不保存真實開獎資料（D-044 乙）。Owner 2026-12-25 於私人 Windows 電腦以固定版本 df3ffcc 驗收 20 個年度檔（96～115），彙總經[獨立稽核](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8054331668)；授權未完全核實（D-031）。20 個上傳原檔為平台唯讀、刪不掉，工程端不讀取。

| 彩種 | 期數 | 最早～最新 | 已驗證區段 |
|---|---|---|---|
| 大樂透 | 2,191 | 2007-01-02～2026-11-27 | 096～115 一段 |
| 威力彩 | 1,968 | 2008-01-24～2026-11-30 | 097～112（1,663 期）；113、114、115 各自一段（年界未核實，T-37） |

缺期、隔離、完整性錯誤皆 0。兩款皆 `STALE`（資料止於 11 月底）與 `GAP_UNVERIFIED`（首期之前無資料；威力彩另有年界）。資料集 72921 網頁標示不定期更新；下載主機 `robots.txt` 於工程環境仍 503（2026-12-25）。

## 任務池（唯一）
任務 T-01～T-74 共 74 號（T-05 併入、T-49 依 D-043 取消，有效 72；T-73、T-74 為 D-048 新增）：DONE 50、LEASED 0、REVIEW 0、READY 0、WAIT 12、BLOCKED 10。

| ID | M | P | 任務 | 角色 | 狀態 | 依賴／解除條件 | 可寫範圍 | 驗收／證據 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| T-08 | M0 | P1 | L-A00 驗收 SPEC 八項與治理文件；Owner 確認 CONSTITUTION | L-A00、Owner | BLOCKED | 解除：簽核留言；證據包 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37) | Issue | 簽核留言 |
| T-02 | M0 | P4 | L-A00 GitHub 雙向通訊核證 | L-A00 | BLOCKED | 解除：L-A00 以 GitHub 回覆；現由 Owner 轉達 | Issue | 回覆含讀到的 SHA |
| T-29 | M7 | P1 | 建立 Streamlit 正式 APP（步驟 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37)） | Owner | WAIT | T-60（發布版本進 `main` 後才通知 Owner） | Streamlit 帳號 | 公開網址 |
| T-35 | M7 | P0 | 正式發布雲端實測：兩彩種選號、360px、手機、記憶體、冷啟動；通過才算正式交付 | L-A04、L-A08 | WAIT | T-29 | Issue | 實測紀錄與截圖 |
| T-68 | M2 | P0 | Owner 手動事項（清單 [#56](https://github.com/Wen-2027/LOTTO_STUDIO/issues/56)） | Owner | BLOCKED | Owner 本機驗收已完成並回傳；解除：獎級規則原文（T-52） | 私人資料目錄 | 交付紀錄含 SHA-256 |
| T-72 | M2 | P0 | 國庫署官方 Open API 研究（L-A00 優先；[#63](https://github.com/Wen-2027/LOTTO_STUDIO/issues/63)） | L-A02 | BLOCKED | 解除：Owner 以瀏覽器取得規格 JSON（gaze 連線被重置）；72921 只給年度 ZIP 連結 | Issue | 實際連線證據；L-A07 |
| T-43 | M2 | P0 | 官方資料使用、第三方雲端處理及再散布書面依據（T-69 A） | Owner、L-A00 | BLOCKED | 解除：Owner 寄出詢問稿 v2（[#56](https://github.com/Wen-2027/LOTTO_STUDIO/issues/56)；含第三方雲端處理與自動取得）與書面回覆；D-051 列為首要 | Issue | 書面回覆 |
| T-37 | M2 | P2 | 威力彩 113～116 年歷史日程官方核實（不擋例行排程，D-049） | L-A02 | BLOCKED | 解除：取得官方公告，或 L-A00 裁示是否接受資料一致性佐證（[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8054331668)）；重查見 [#9](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8052533911) | `data/schedule.py` | 出處與測試；固定設定不得登錄為已核實 |
| T-41 | M2 | P2 | 私人永久儲存部署（建議 NAS） | L-A02、Owner | BLOCKED | 解除：L-A00 允許上機、Owner 提供 NAS 型號、DSM、Container Manager、空間、STOCK_FUND 時段、USB；上機前處理 403 後續打與超過一天的 Retry-After（[#70 P3](https://github.com/Wen-2027/LOTTO_STUDIO/pull/70#issuecomment-8053352255)） | 部署腳本 | 不開入站埠、隔離 STOCK_FUND |
| T-42 | M2 | P3 | 備份 3-2-1 與還原演練 | L-A02 | WAIT | T-41 | 部署腳本 | 一次成功還原紀錄 |
| T-44 | M2 | P4 | 第二合法來源交叉核對（Q11） | L-A02 | WAIT | 出現第二個已確認權利的來源 | `data/` | 衝突隔離測試 |
| T-48 | M4 | P2 | S06、S07、S13 啟用；真實歷史可行性與預設值 | L-A05 | WAIT | 大樂透已過[稽核](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8054331668)；威力彩只測 097～112，App 實際用最新區段（115 年），待年界裁示（T-37）後以該區段重測 | `engine/`、`ui/`、`scripts/` | SPEC 1.4 實測表；L-A07 |
| T-50 | M7 | P3 | 雲端引擎耗時與併發容量（正式發布驗收）；含 D-046 兩項限制複查 | L-A05 | WAIT | T-29 | `engine/` | 雲端量測；實測前不得標記正式驗收通過（D-047） |
| T-52 | M5 | P2 | 113 年起獎級規則原文與版本化 | L-A08 | BLOCKED | 解除：Owner 手動下載規則原文（來源禁自動取得）；2026-12-25 重查：現行頁獎級同已核實版，適用起期未證實 | `domain/prizes.py` | 官方出處；L-A07 |
| T-56 | M6 | P1 | 開獎時間官方出處核實（不擋例行排程，D-049） | L-A08 | BLOCKED | 解除：讀到官方原文；排程採 Owner 固定設定，不再詢問 Owner | Issue | 出處與核實日 |
| T-31 | M6 | P2 | 開獎後 4 小時自動更新（D-035、D-049，SPEC 8.5） | L-A02 | WAIT | NAS 排程已併入（#71）；解除：NAS 實機（T-41）、能及時取得最新期的合法來源；雲端另待第三方處理權利（T-43） | `data/`、`deploy/nas/` | L-A07 |
| T-57 | M6 | P3 | 更新失敗通知與 STALE 監看 | L-A02 | WAIT | 監看指令已併入（#71）；解除：NAS 實機（T-41）驗收通知 | `data/` | 虛構失敗情境測試；L-A07；實機通知未驗 |
| T-58 | M7 | P3 | 雲端部署回復與休眠喚醒驗證（正式發布驗收） | L-A08 | WAIT | T-29 | Issue | 實測紀錄 |
| T-60 | M7 | P0 | 併入 `main`（正式版本） | L-A04 | WAIT | T-59、L-A00 驗收 | `main` | 正式網址與回復點 |
| T-03 | M7 | P1 | `main`／`next` 分支保護 | Owner | BLOCKED | 解除：Owner 設定（步驟 [#37](https://github.com/Wen-2027/LOTTO_STUDIO/issues/37)） | GitHub 設定 | API 顯示 protected |
| T-59 | M7 | P1 | G-REL 發布清單與發布稽核 | L-A04、L-A07 | WAIT | T-03、T-08、M1～M6（T-44 除外） | Issue | PASS |
| T-63 | M8 | P2 | 117 年起開獎日程 | L-A02 | WAIT | 官方公告發布 | `data/schedule.py` | 出處與測試 |

## 施工中紀錄
未列者無有效租約、修復 0；`claude/lock-*` 分支不刪，是否持有以本表為準。心跳以可觀察進展為準（GOVERNANCE 6.1）。

| ID | 鎖／代次 | 租約到期（UTC） | 心跳 | 修復 |
|---|---|---|---|---|

## 已完成（保留證據，不重做）
逐項驗收連結見[前版本表](https://github.com/Wen-2027/LOTTO_STUDIO/blob/4719b6ae78ca0b4448ef1d0bf3c240b132a9a0bc/CHECKPOINT.md)；T-27 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/35#issuecomment-8028226254)；T-26、T-28 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/38#issuecomment-8032461852)；T-23、T-30、T-34、T-36 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/48#issuecomment-8032795988)；T-39 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/51#issuecomment-8033145895)；T-33、T-61、T-65 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/52#issuecomment-8033379785)；T-18 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/55#issuecomment-8033636685)；T-45、T-62 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/57#issuecomment-8034119262)；T-32、T-66 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/58#issuecomment-8034536948)；T-40、T-67、T-69 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/61#issuecomment-8035097962)（NAS 未上機）；T-46、T-51、T-55、T-64 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/62#issuecomment-8035862810)（真實資料未驗）；T-54、T-70 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/64#issuecomment-8036128743)（Windows 已由 Owner 實跑；NAS 實機未驗）；T-71 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/pull/66#issuecomment-8038196524)（低速僅模擬，D-046）。T-10、T-38、T-47、T-53 [稽核](https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8054331668)（有限制：威力彩統計與回測止於 112 年、大樂透 113 年起獎級未測、授權未完全核實）。T-05 併入 T-10。

| M | 任務 |
|---|---|
| M0 | T-01、T-04、T-09、T-14、T-15、T-19、T-33、T-34 |
| M7（提前完成） | T-62 |
| M1 | T-71、T-66、T-07、T-11、T-12、T-13、T-16、T-17、T-20、T-21、T-24、T-25、T-26、T-27、T-28、T-61 |
| M3、M5 | T-47、T-53、T-54、T-46、T-51、T-55、T-45、T-23、T-30、T-65 |
| M8 | T-64 |
| M2 | T-10、T-38、T-73、T-70、T-40、T-67、T-69、T-32、T-06、T-18、T-22、T-36、T-39 |
| M6 | T-74 |

## 發布前置（只擋進 `main`，D-021）
T-08、T-03，另見 T-59。

## 自主續工
每小時排程＋事件喚醒（GOVERNANCE 6.1）。實測證據、未驗項與巡檢紀錄見 [#40](https://github.com/Wen-2027/LOTTO_STUDIO/issues/40)。帳號額度中斷後的自動恢復未實測。
