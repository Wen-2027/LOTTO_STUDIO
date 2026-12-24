# 真實資料匯入與驗收（D-044，T-70）

在 **Owner 的私人電腦或 NAS** 執行。工程端不接觸真實資料。一個指令依序做：登錄（SHA-256）→ 匯入 → 健康檢查 → 統計／均勻性檢定 → 回測摘要 → 產生一份只含彙總的報告。

## 準備（一次）
- 取得稽核通過的完整 SHA 的原始碼，解壓到自己的資料夾。
- 年度檔保持官方檔名（`2007.zip`…`2026.zip`），放在同一個資料夾，該資料夾只放官方年度檔；另開一個**私人資料目錄**。兩者都不要放在原始碼資料夾、雲端同步資料夾或網路磁碟。

## Windows（PowerShell；未在 Windows 實測）
安裝 Python 3.12，在原始碼資料夾執行：

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install --require-hashes -r requirements.txt
.venv\Scripts\python -I -B scripts\data_cli.py --data-dir D:\lotto\data accept --zips D:\lotto\zips --decision https://github.com/Wen-2027/LOTTO_STUDIO/issues/9#issuecomment-8036139629
```

前兩行只需第一次。第三行就是驗收指令，路徑換成自己的。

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
- 報告內容：各檔 SHA-256（供 D-030 稽核比對）、年度涵蓋、各彩種健康狀態與筆數、均勻性檢定、回測命中彙總。**沒有任何開獎號碼**、各號次數、遺漏期數或本機路徑；區段只列起訖期別與日期。少於 50 期不輸出統計。
- 某個檔失敗時會列出檔名、階段與原因（不引用檔案內容），其他檔照常處理；結束碼 1。
- 可重複執行，不會重複登錄或重複匯入。缺的年度之後補放進資料夾再跑一次即可。
- 預設回測最近 100 期（`--backtest-periods N` 可改，少於 50 期不輸出回測）。4 核 x86 上以虛構資料量測約 8 分鐘；NAS 可能慢很多，且可能出現時間上限（報告會列出期數）。

「授權未完全核實」的限制照舊（D-031）：僅私人保存與分析，不得公開散布。
