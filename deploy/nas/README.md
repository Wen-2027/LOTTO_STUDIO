# NAS 永久儲存與更新工作（T-67、T-40）

**狀態：未在任何實機驗收。** 本庫不含開獎資料；資料只留在 NAS（D-031：僅私人保存與分析，不得散布）。

## 隔離與安全
- 專用共用資料夾（以下稱 `LOTTO_ROOT`）與專用非管理員帳號；該帳號對 STOCK_FUND 資料夾設為拒絕存取。compose 只掛 `LOTTO_ROOT` 底下三個子目錄。
- 不開任何入站埠、不做 DSM 公網曝露、不掛 self-hosted runner、不掛 docker socket。
- 容器非 root、唯讀根檔案系統、移除 capabilities；上限 1 vCPU、1 GB、128 程序。
- compose 不限制對外連線。程式只請求自身白名單內的官方主機；啟用「發布」時另連 `api.github.com`；安裝相依套件（`setup`）另需 pypi.org。要強制限制請用 NAS 防火牆。
- 排程時刻請避開 STOCK_FUND 的工作時段。

## 目錄
| 路徑 | 內容 | 權限 |
|---|---|---|
| `LOTTO_ROOT/code` | 受審 SHA 的原始碼 | 容器唯讀 |
| `LOTTO_ROOT/data` | 資料、快照 `releases/`、發布紀錄 `publish_state.json` | 專用帳號可寫 |
| `LOTTO_ROOT/deps` | Python 虛擬環境 | 只有 `setup` 可寫 |

## 安裝（Owner 操作）
1. 先建立 `code`、`data`、`deps` 三個子目錄並把擁有者設為專用帳號（否則 Docker 可能以 root 建立，容器寫不進去）。
   取得**稽核通過的完整 SHA** 的原始碼，解壓到 `LOTTO_ROOT/code`。不要自動追 `main`。
2. 在另一台電腦以同一 SHA 執行 `python3 deploy/nas/nas_run.py --print-digest`，取得程式摘要值。
3. 在 NAS 的 compose 專案建立環境設定（勿放入版本庫）：`LOTTO_ROOT`、`LOTTO_UID`、`LOTTO_GID`、`LOTTO_CODE_SHA`、`LOTTO_CODE_DIGEST`。
4. `docker compose --profile setup run --rm setup`（從 `code/requirements.txt` 取資料層需要的套件，以雜湊驗證安裝；含發布加密所需的 `cryptography`、`cffi`、`pycparser`。先前裝過的環境升級後須重跑一次）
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

## 發布加密資料包到私人庫（D-063）

**現況：傳輸未授權。** 程式內放行清單 `CLOUD_TRANSFER_ALLOWED` 為空，發布一律拒絕、不連線；排程只記一行訊息，資料更新照常算成功。**只做下列設定不會生效**：Owner 授權傳輸後，工程端須另開 PR 把來源 ID（Owner 匯入與 NAS 下載是兩個不同 ID）加入放行清單，經 L-A07 稽核，再更新 NAS 與 APP 的程式版本。清單非空後若有資料列不在清單內，該次發布算失敗，`status` 列 `publish_failed`。下列項目可待授權後建立，未在真實 GitHub 驗證。

### Owner 需建立（約 10 分鐘；依 GitHub 官方文件 4810584，畫面不同時以實際為準）
開啟預填連結後核對粗體項目即可。權杖與金鑰只顯示一次，存進自己的密碼管理工具；**不要貼到對話、Issue 或任何 Repository**。

1. **私人庫**：開啟 <https://github.com/new?name=lotto-bundle&visibility=private>，確認 Visibility 是 **Private**，加入 **README**（否則沒有分支可寫），按 Create repository。建立後預設分支須為 `main`。此庫只放加密資料包 `draws.lsbundle`，不要邀請協作者。
2. **讀取權杖（給 APP）**：開啟 <https://github.com/settings/personal-access-tokens/new?name=lotto-app-read&expires_in=90&contents=read>，Repository access 選 **Only select repositories** 並只勾該庫，確認 Contents 是 **Read-only**，按 Generate token。
3. **寫入權杖（給 NAS）**：開啟 <https://github.com/settings/personal-access-tokens/new?name=lotto-nas-write&expires_in=90&contents=write>，同樣只勾該庫，確認 Contents 是 **Read and write**。兩把不可互換：寫入權杖不得放進 APP。
   **不要選 All repositories**：那會讓寫入權杖能改你帳號下所有庫，包含公開程式庫。建立後在權杖頁面確認只列出 1 個庫。
4. **金鑰**：在 Windows PowerShell 執行下列指令，保存印出的一行（遺失就無法解開既有資料包，須換新金鑰重新發布）：

```
py -3.12 -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())"
```

5. **最低時間**：APP 拒絕早於此時間建立的資料包。首次設定取當下的 UTC 時間。年份必須是西元（例如 2026）；APP 會拒絕早於 2026-12 的值。輪替時的時間 T 也用同一指令：

```
[DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ", [cultureinfo]::InvariantCulture)
```

### NAS 設定
在 compose 環境設定加入（勿放入版本庫；NAS 管理員可由容器設定看到這些值）：`LOTTO_STUDIO_BUNDLE_REPO=<擁有者>/<庫名>`、`LOTTO_STUDIO_BUNDLE_WRITE_TOKEN=<寫入權杖>`、`LOTTO_BUNDLE_KEY=<金鑰>`，再 `docker compose up -d updater`。`LOTTO_STUDIO_BUNDLE_REPO` 留空即不發布。權杖只由環境變數讀取，不作指令參數。

- 更新與快照成功後自動發布；兩個觀測檔、金鑰與程式版本都沒變就不重送（紀錄在 `data/publish_state.json`）。
- 只寫入回報 `private=true` 的庫，且拒絕公開程式庫。
- 傳輸未授權以外的失敗（權杖、網路、庫非私人等）：該次執行結束碼非 0，`status` 列 `publish_failed`。下次有到期期別時再送；要立即重送用下列指令。
- 立即發布（前綴見「日常指令」）：`/app/scripts/data_cli.py --data-dir /data publish --github`；加 `--force` 則資料未變也重送。

### APP（Streamlit secrets）
下列四項須是**最上層**鍵（寫在任何 `[區段]` 之前，Streamlit 才會設成環境變數）；不要同時設定 `LOTTO_STUDIO_BUNDLE_DIR`。另需 `[auth]`（OIDC 登入）與 `[owner]`。

```toml
LOTTO_STUDIO_BUNDLE_REPO = "<擁有者>/<庫名>"
LOTTO_STUDIO_BUNDLE_REPO_TOKEN = "<讀取權杖>"
LOTTO_BUNDLE_KEY = "<金鑰>"
LOTTO_STUDIO_BUNDLE_MIN_TIME = "<最低時間>"
```

APP 暫存密文最多 10 分鐘，NAS 新發布或修正最遲約 10 分鐘後生效（重啟 APP 立即生效）。

### 從資料包還原（災難復原與演練）
從私人庫下載 `draws.lsbundle`，在任一台裝好本專案的電腦設定環境變數 `LOTTO_BUNDLE_KEY` 後執行；目的資料夾必須尚不存在。只還原兩個觀測檔，不含原始年度檔。

```
python -I -B scripts/data_cli.py unpack --bundle <下載的檔案> --to <新資料夾>
```

### 輪替（至多每 90 天；懷疑外洩時立即）
1. 建立兩把新權杖與新金鑰，更新 NAS 設定並 `docker compose up -d updater`。
2. 記下目前 UTC 時間 T，執行 `publish --github --force`。
3. APP 更新讀取權杖與金鑰，並把**最低時間提高到 T**（縮小 APP 重啟後可回放舊資料包的範圍），重啟 APP。Community Cloud 閒置 12 小時即休眠，重啟是常態，平時真正擋舊包的就是這個時間；可隨時只做第 2、3 步提高它，不必等輪替。
4. 刪除舊權杖。

資料庫的 git 歷史保留每一版舊密文：金鑰外洩時舊版同樣可被解開，換金鑰不能補救，須刪除該庫後重建。

## 併發鎖
寫入資料的指令互斥（`data/.lock`）。鎖由核心持有，程序結束、被終止或重開機即自動釋放，殘留的鎖檔不需刪除。等待超過 `--lock-timeout`（預設 600 秒）即失敗並顯示持有者。只適用本機磁碟區，不要把 `data` 放在 SMB／NFS。

## 備份
快照用硬連結節省空間，**不是備份**。把 `LOTTO_ROOT/data` 另存到 USB 硬碟（用戶端加密）與一份異地副本；密碼由 Owner 保管。快照不自動刪除，容量需自行監看。

## 未驗
NAS 型號、DSM 版本、Container Manager 與 CPU 架構是否支援；compose 語法在該版本的相容性；硬連結；記憶體上限是否足夠（年度檔大小未知）；NAS 能否連到官方主機；年度檔實際更新頻率；`setup` 在 NAS CPU 架構上是否有對應的預編譯套件。
