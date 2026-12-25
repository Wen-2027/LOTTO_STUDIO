# NAS 永久儲存與更新工作（T-67、T-40）

**狀態：未在任何實機驗收。** 本庫不含開獎資料；資料只留在 NAS（D-031：僅私人保存與分析，不得散布）。

## 隔離與安全
- 專用共用資料夾（以下稱 `LOTTO_ROOT`）與專用非管理員帳號；該帳號對 STOCK_FUND 資料夾設為拒絕存取。compose 只掛 `LOTTO_ROOT` 底下三個子目錄。
- 不開任何入站埠、不做 DSM 公網曝露、不掛 self-hosted runner、不掛 docker socket。
- 容器非 root、唯讀根檔案系統、移除 capabilities；上限 1 vCPU、1 GB、128 程序。
- compose 不限制對外連線。程式只請求自身白名單內的官方主機；安裝相依套件（`setup`）另需 pypi.org。要強制限制請用 NAS 防火牆。
- 排程時刻請避開 STOCK_FUND 的工作時段。

## 目錄
| 路徑 | 內容 | 權限 |
|---|---|---|
| `LOTTO_ROOT/code` | 受審 SHA 的原始碼 | 容器唯讀 |
| `LOTTO_ROOT/data` | 資料、快照 `releases/` | 專用帳號可寫 |
| `LOTTO_ROOT/deps` | Python 虛擬環境 | 只有 `setup` 可寫 |

## 安裝（Owner 操作）
1. 先建立 `code`、`data`、`deps` 三個子目錄並把擁有者設為專用帳號（否則 Docker 可能以 root 建立，容器寫不進去）。
   取得**稽核通過的完整 SHA** 的原始碼，解壓到 `LOTTO_ROOT/code`。不要自動追 `main`。
2. 在另一台電腦以同一 SHA 執行 `python3 deploy/nas/nas_run.py --print-digest`，取得程式摘要值。
3. 在 NAS 的 compose 專案建立環境設定（勿放入版本庫）：`LOTTO_ROOT`、`LOTTO_UID`、`LOTTO_GID`、`LOTTO_DRAW_TIME`、`LOTTO_CODE_SHA`、`LOTTO_CODE_DIGEST`。
4. `docker compose --profile setup run --rm setup`（從 `code/requirements.txt` 取資料層需要的套件，以雜湊驗證安裝）
5. `docker compose up -d updater`

`LOTTO_DRAW_TIME` 例如 `20:30`，**官方開獎時間出處尚未核實**；延遲預設 4 小時，即次日 00:30（Asia/Taipei）。每天執行一次，涵蓋加開與延期。摘要值只能擋「版本放錯或被改動」，擋不住同時能改程式與設定的人。

## 匯入、逾期與重試
- 年度檔的成員名與欄位已內建，下載後直接匯入；`LOTTO_IMPORT_PLAN` 只在要覆寫時才設。
- 更新後依版本化開獎日程比對應有的開獎日（開獎時間＋延遲，Asia/Taipei），逾期未取得者標 `STALE`。日程未核實的日子只計為 `SCHEDULE_UNVERIFIED`，不推測（威力彩 113 年起整段如此，因此不會觸發重試）。
- 只有「24 小時內剛到期」的期別仍缺時才重試：預設最多 3 次、間隔 60 分鐘。只有「間隔＋三個指令逾時上限（`LOTTO_RUN_TIMEOUT`）」仍早於下次排程時才啟動重試。
- 不重試：403、robots.txt 拒絕、429 限流，以及伺服器用 `Retry-After` 要求等候超過重試間隔（或格式無法解讀）。隔日排程仍會照常請求。
- 某個年度檔匯不進來時，其他年度照常匯入並建立快照；`update` 回結束碼 4，失敗的年度、彩種與原因寫在輸出與 `update_log.jsonl`（狀態 `partial`）。這些年度不會只因缺資料而每天重抓；修正後可用 `years --years <年> --refresh <年>` 手動重抓。
- 若實測發現來源是月更，可把 `LOTTO_RETRY_MAX` 設為 0。

## 日常指令
前綴：`docker compose run --rm updater /deps/venv/bin/python -I -B`

| 目的 | 接在前綴之後 |
|---|---|
| 立即更新並快照（不重試） | `/app/deploy/nas/nas_run.py --once` |
| 查逾期開獎日 | `/app/scripts/data_cli.py --data-dir /data due --draw-time 20:30` |
| 驗證快照 | `/app/scripts/data_cli.py --data-dir /data verify --snapshot /data/releases/<時間戳>` |
| 還原演練（還原到暫存目錄後刪除） | `/app/scripts/data_cli.py --data-dir /data restore --snapshot /data/releases/<時間戳>` |
| 實際還原到新的空目錄 | 同上再加 `--to /data/restore-<日期>` |

`snapshot` 會印出 `sums_sha256`；另外記下它，驗證時加 `--expect <值>` 才能發現清單連同檔案一起被改。建議每月做一次還原演練。

匯入真實年度檔的一次性指令見 [acceptance](../acceptance.md)。

## 併發鎖
寫入資料的指令互斥（`data/.lock`）。鎖由核心持有，程序結束、被終止或重開機即自動釋放，殘留的鎖檔不需刪除。等待超過 `--lock-timeout`（預設 600 秒）即失敗並顯示持有者。只適用本機磁碟區，不要把 `data` 放在 SMB／NFS。

## 備份
快照用硬連結節省空間，**不是備份**。把 `LOTTO_ROOT/data` 另存到 USB 硬碟（用戶端加密）與一份異地副本；密碼由 Owner 保管。快照不自動刪除，容量需自行監看。

## 未驗
NAS 型號、DSM 版本、Container Manager 與 CPU 架構是否支援；compose 語法在該版本的相容性；硬連結；記憶體上限是否足夠（年度檔大小未知）；NAS 能否連到官方主機；年度檔實際更新頻率；`setup` 在 NAS CPU 架構上是否有對應的預編譯套件。
