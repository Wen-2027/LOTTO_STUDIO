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
3. 在 NAS 的 compose 專案建立環境設定（勿放入版本庫）：`LOTTO_ROOT`、`LOTTO_UID`、`LOTTO_GID`、`LOTTO_CODE_SHA`、`LOTTO_CODE_DIGEST`。
4. `docker compose --profile setup run --rm setup`（從 `code/requirements.txt` 取資料層需要的套件，以雜湊驗證安裝）
5. `docker compose up -d updater`

## 排程（D-049，Owner 固定設定）
| 彩種 | 開獎（Asia/Taipei） | 自動更新 |
|---|---|---|
| 大樂透 | 週二、五 20:30 | 週三、六 00:30 |
| 威力彩 | 週一、四 20:30 | 週二、五 00:30 |

容器每天 00:30 醒來先做 `due` 檢查：沒有應到期或缺期就不發任何請求；有登錄的加開日隔天、或有缺期時也會抓。開獎時間與週期是營運設定，**不代表官方出處已核實**，也不影響歷史資料的連續性判定。`LOTTO_DRAW_TIME`（預設 20:30）與 `LOTTO_DELAY_HOURS`（預設 4）可覆寫。摘要值只能擋「版本放錯或被改動」，擋不住同時能改程式與設定的人。

### 延期、停開、臨時加開
在 `LOTTO_ROOT/data/schedule_exceptions.json` 填公告日期（延期＝原日期停開＋新日期加開），下次檢查即生效；格式錯誤時 `due` 失敗、排程照常更新：

```json
{"L": {"added": ["2027-02-05"], "cancelled": []}, "P": {"added": [], "cancelled": []}}
```

## 匯入、逾期與重試
- 年度檔的成員名與欄位已內建，下載後直接匯入；`LOTTO_IMPORT_PLAN` 只在要覆寫時才設。
- 更新後依版本化開獎日程比對應有的開獎日（開獎時間＋延遲，Asia/Taipei），逾期未取得者標 `STALE`。官方日程未核實的日子依上表固定週期判定應到期，並保留 `SCHEDULE_UNVERIFIED` 標記（清單見 `overdue_by_owner_setting`）。
- 只有「24 小時內剛到期」的期別仍缺時才重試：預設最多 3 次、間隔 60 分鐘。只有「間隔＋三個指令逾時上限（`LOTTO_RUN_TIMEOUT`）」仍早於下次排程時才啟動重試。
- 不重試：401、403、451、robots.txt 拒絕、429 限流，以及伺服器用 `Retry-After` 要求等候超過重試間隔（或格式無法解讀）。
- 暫停請求（寫入 `data/request_hold.json`，重啟後仍有效；`update` 與 `--once` 期間回結束碼 2、不發任何請求）：
  - 401、403、451：停到下一個開獎期別到期（任一彩種的下一個應開獎日＋延遲）。
  - `Retry-After`：依要求的時間等滿（超過一天也一樣）；格式無法解讀時比照上列拒絕。
  - 429、5xx 未帶 `Retry-After`：不暫停，隔日排程照常請求。
  - 確認可提早恢復時，刪除該檔即可；檔案損毀時也不發請求，需刪除。手動的 `index`、`years`、`probe` 不受此檔限制。
- 某個年度檔匯不進來時，其他年度照常匯入並建立快照；`update` 回結束碼 4，失敗的年度、彩種與原因寫在輸出與 `update_log.jsonl`（狀態 `partial`）。這些年度不會只因缺資料而每天重抓；修正後可用 `years --years <年> --refresh <年>` 手動重抓。
- 若實測發現來源是月更，可把 `LOTTO_RETRY_MAX` 設為 0。

## 日常指令
前綴：`docker compose run --rm updater /deps/venv/bin/python -I -B`

| 目的 | 接在前綴之後 |
|---|---|
| 立即更新並快照（不重試） | `/app/deploy/nas/nas_run.py --once` |
| 查逾期開獎日 | `/app/scripts/data_cli.py --data-dir /data due` |
| 監看（有問題時結束碼 1） | `/app/scripts/data_cli.py --data-dir /data status` |
| 驗證快照 | `/app/scripts/data_cli.py --data-dir /data verify --snapshot /data/releases/<時間戳>` |
| 還原演練（還原到暫存目錄後刪除） | `/app/scripts/data_cli.py --data-dir /data restore --snapshot /data/releases/<時間戳>` |
| 實際還原到新的空目錄 | 同上再加 `--to /data/restore-<日期>` |

`snapshot` 會印出 `sums_sha256`；另外記下它，驗證時加 `--expect <值>` 才能發現清單連同檔案一起被改。建議每月做一次還原演練。

匯入真實年度檔的一次性指令見 [acceptance](../acceptance.md)。

## 失敗通知
`status` 在最近一次更新不是 `ok`、或有逾期超過一天的期別時回結束碼 1，不對外發送任何訊息。可用 DSM「任務排程表」每天執行上表指令，並勾選「僅在指令異常終止時寄送執行詳情」（DSM 功能，本專案未在實機驗證）。

## 併發鎖
寫入資料的指令互斥（`data/.lock`）。鎖由核心持有，程序結束、被終止或重開機即自動釋放，殘留的鎖檔不需刪除。等待超過 `--lock-timeout`（預設 600 秒）即失敗並顯示持有者。只適用本機磁碟區，不要把 `data` 放在 SMB／NFS。

## 備份
快照用硬連結節省空間，**不是備份**。把 `LOTTO_ROOT/data` 另存到 USB 硬碟（用戶端加密）與一份異地副本；密碼由 Owner 保管。快照不自動刪除，容量需自行監看。

## 未驗
NAS 型號、DSM 版本、Container Manager 與 CPU 架構是否支援；compose 語法在該版本的相容性；硬連結；記憶體上限是否足夠（年度檔大小未知）；NAS 能否連到官方主機；年度檔實際更新頻率；`setup` 在 NAS CPU 架構上是否有對應的預編譯套件。
