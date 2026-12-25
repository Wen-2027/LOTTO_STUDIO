# 真實資料匯入與驗收（D-044，T-70）

在 **Owner 的私人電腦或 NAS** 執行。工程端不接觸真實資料。一個指令依序做：登錄（SHA-256）→ 匯入 → 健康檢查 → 統計／均勻性檢定 → 走步回測 → 選號可行性 → 產生一份只含彙總的報告。畫面會逐步印出目前階段。

## 準備（一次）
- 取得稽核通過的完整 SHA 的原始碼，解壓到自己的資料夾。
- 年度檔保持官方檔名（`2007.zip`…`2026.zip`），放在同一個資料夾，該資料夾只放官方年度檔；另開一個**私人資料目錄**。兩者都不要放在原始碼資料夾、雲端同步資料夾或網路磁碟。

## Windows（PowerShell；Owner 回報 2026-12-25 實跑成功：Python 3.12.10）
**先解壓到短路徑**，例如把整個專案資料夾放成 `D:\ls`。Windows 預設路徑上限 260 字元；本專案相依套件最深的相對路徑為 120 字元，加上 `\.venv\Lib\site-packages\`（25 字元），專案根目錄超過 114 字元就會安裝失敗。GitHub 壓縮檔的資料夾名稱有 53 字元，在「下載」內「全部解壓縮」產生雙層資料夾時，長度為 272＋使用者名稱字數，必定超過。已失敗時：刪除 `.venv`，把資料夾移到短路徑，重做下列指令。不需要改系統設定。

安裝 Python 3.12，在原始碼資料夾執行：

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --require-hashes -r requirements.txt
.venv\Scripts\python -I -B scripts\data_cli.py --data-dir D:\lotto\data accept --zips D:\lotto\zips --decision https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8036139629
```

前兩行只需第一次。第三行就是驗收指令，路徑換成自己的。

## Windows 補跑（首輪已跑完 `accept` 者；D-052）
不需要 ZIP、不重新匯入。`recheck` 只讀首輪資料目錄內已匯入的資料，除報告檔外不寫入任何東西。

1. 把新版原始碼解壓到**另一個短路徑**（例如 `D:\ls2`）。首輪的資料夾（例如 `D:\ls`）保留，不要搬動或改名。
2. 直接沿用首輪的 `.venv`，不用重裝：本版 `requirements.txt` 比 `df3ffcc` 多三個套件（雲端發布用），`recheck` 不使用。程式請下載 L-A04 隨指令提供的完整 commit SHA。
3. 在**新版**資料夾執行這一個指令（`.venv` 與資料目錄換成自己的；資料目錄就是首輪的 `--data-dir`）：

```
D:\ls\.venv\Scripts\python -I -B scripts\data_cli.py --data-dir D:\lotto\data recheck
```

4. **只回傳印出的那一個 `recheck-….json`**。

- 耗時：4 核 x86 上以虛構資料（威力彩單一區段 1,900 期）量測約 2 分鐘；最新區段與最長區段不同時另跑一次，真實資料常觸發放寬時會更久。
- 預設只重跑威力彩（D-052 只改變威力彩的跨年接合）。大樂透首輪結果照收；被要求時才加 `--game L`（可與 `--game P` 並列）。
- 內容與 `accept` 報告相同的彙總項目，另有 `mode`、本次參數、manifest 記錄的各 ZIP SHA-256（供與首輪報告對照）及 `health.corroborated_boundaries`。該欄位為 `null` 表示使用的版本不含 D-052，請先確認版本。
- 隱私規則同下節。之後新增資料不足 50 期時不要再回傳（兩份相減會透露那幾期的部分特徵）。**同一批資料只回傳一份**：不要改 `--backtest-periods` 或 `--game` 多跑幾份分別回傳，報告之間相減可能透露單期線索。

## Linux
```
python3.12 -m venv .venv && .venv/bin/python -m pip install --require-hashes -r requirements.txt
.venv/bin/python -I -B scripts/data_cli.py --data-dir ~/lotto/data accept --zips ~/lotto/zips --decision https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8036139629
```

## NAS（完成 [NAS 部署](nas/README.md) 的 `setup` 之後；未在實機驗收）
把 ZIP 放到 `LOTTO_ROOT/zips`，在 compose 專案目錄執行（`/volume1/lotto` 換成實際的 `LOTTO_ROOT`）：

```
docker compose run --rm -v /volume1/lotto/zips:/zips:ro updater /deps/venv/bin/python -I -B /app/scripts/data_cli.py --data-dir /data accept --zips /zips --decision https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8036139629
```

## 結果
- 結束時印出 `report (aggregates only): …`。**只回傳這一個 JSON 檔**，不要回傳資料目錄或 ZIP。
- 報告內容（`report_version` 2，D-048）：

| 對應任務 | 內容 |
|---|---|
| T-38 資料健康 | 各檔 SHA-256、年度涵蓋、各彩種狀態與筆數、各年度筆數、缺期／衝突／異常的**期別編號**逐筆清單（至多 500 筆）、各年度開獎星期分布與末期日期（供歷史日程驗證；不用於推定例行開獎星期，D-049） |
| T-47 統計 | 均勻性檢定、統計彙總、與另一套直接算法的交叉核對（只回報是否相符）、特別號／第二區鄰號率與重號率 |
| T-48 可行性 | 預設條件下 m=5 與上限（大樂透 8、威力彩 6）的狀態、放寬步數、放寬了哪些條件、\|F\|、暫停條件、耗時 |
| App 實際區段 | 最新已驗證區段與最長區段不同時（`latest_segment_used`），另以最新區段重跑統計、回測與可行性（鍵名加 `_latest_segment`；核對不符的階段記為 `check_latest_segment`）。最新區段很短時回測暖身期數極少，結果不宜與最長區段直接比較 |
| T-53 回測 | 命中彙總與檢定、洩漏與重現檢查、固定種子隨機策略是否落在 99.9% 區間 |

  **沒有任何開獎號碼**、各號次數、遺漏期數、冷熱號清單或本機路徑。放寬步數是引擎回傳值，標記未確認者不代表最少。少於 50 期不輸出統計、回測與可行性。
- 某個檔失敗、某一步出錯或任一核對未通過（交叉核對、洩漏與重現、隨機對照）時，會列出檔名、階段與原因（不引用檔案內容），其他部分照常處理；結束碼 1。報告仍會產生，照樣回傳。
- 可重複執行，不會重複登錄或重複匯入。缺的年度之後補放進資料夾再跑一次即可。
- 預設回測最近 100 期（`--backtest-periods N` 可改，少於 50 期不輸出回測）。4 核 x86 上以虛構資料（大樂透 2,100 期、威力彩 1,500 期）量測約 3 分鐘；真實資料若常觸發放寬會久很多（理論上限約 2 小時）。NAS 的 compose 限 1 vCPU，估計慢數倍（未實測）。
- 已用舊版工具跑完的報告照收，不需為此重跑（D-048）。
- 同一批資料回傳一次即可，不要用不同 `--backtest-periods` 各回傳一份（兩份的命中總數相減會透露單期線索）。

「授權未完全核實」的限制照舊（D-031）：僅私人保存與分析，不得公開散布。
