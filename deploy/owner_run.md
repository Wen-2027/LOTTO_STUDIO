# 集中實機指令包（T-180）

固定版：`3d24281eff6b62b349ae388fa4e4cfbf95dbae12`（第三批發布的受審版本；`main`＝`f7217f9` 與它內容相同）。**本檔經 L-A07 核證併入後才執行。** 做一次即可。需要您在場的部分排平日台北 19:00 之後（以您實際在電腦前為準），避開 NAS 保留時段與 NAS 上其他排程。

- **NAS 不用動**：維持 `19951fd`，本包不重裝、不升級。
- **不重做**：12-25 資料驗收、12-27 NAS 升級回報與 `--slow` 研究核對（已 PASS）、歷史對獎（D-109 免驗）。步驟 2 的 `research_check` 沒有「只跑新增部分」的選項，規則與條件會順帶再比一次；不含 `--slow`。
- 任何拒絕、錯誤或「不符」：停在那裡、回報那幾行，不要改參數重試。

## 一覽

「可結案」指跑完回傳、經 L-A07 核證後才算。耗時欄的「未知」＝沒有在您的電腦量過。

| 步驟 | 內容 | 優先 | 可否取消 | 預估耗時 | 回傳或保存 | 可結案／補什麼 |
|---|---|---|---|---|---|---|
| 1 | 下載固定版、安裝套件 | 1（步驟 2～4 的前提） | 可，稍後再做 | 未知 | 不用回傳 | 無 |
| 2 | 一次跑完本機核對 | 1 | Ctrl+C；**不能續跑**（改做下方單項） | 未知（程式說明：可能數小時） | 「核對彙總」起的全部文字 | T-93、T-95、T-144；T-102 的自我核對部分；T-50 電腦端量測（不判定通過） |
| 3 | 全歷史回測 | 2 | Ctrl+C；同一指令續跑 | 未知（程式說明：可能數小時以上） | 完成後印出的全部文字；進度檔留著 | T-102（連同步驟 2） |
| 4 | 單核心耗時量測 | 3 | 可直接略過 | 未知 | 全部輸出 | T-50 補充資料（不判定） |
| 手1～手4 | 手機：資料、版面、選號、進階 | 1 | 可分次 | 未知 | 見下表 | T-35 部分；手3 兼 T-50 雲端單次耗時 |
| 手5～手7 | 手機：書籤、本機保存、休眠 | 2 | 可略過 | 未知 | 見下表 | 手7：T-58 的休眠喚醒部分 |
| 日期一 | 12-29 新期取證 | 1（做過就略過） | 過期即記未取得 | 未知 | 期別與同步時間 | T-31 部分 |
| 日期二 | 2027-01-06 缺期查年度檔 | 2 | 可延後 | 未知 | 結果一句話 | T-31 缺期部分 |

## 步驟 1：準備（Windows PowerShell，一次）
需要 Python 3.12。一個區塊貼一次，上一行沒有錯誤才貼下一行。`C:\ls3\app` 已存在時第四行會失敗：停下回報，不要覆蓋。首輪資料夾與 `C:\ls-nas` 不動。

```powershell
py -3.12 -V
```
```powershell
New-Item -ItemType Directory -Force C:\ls3
```
```powershell
Invoke-WebRequest "https://github.com/Wen-2027/LOTTO_STUDIO/archive/3d24281eff6b62b349ae388fa4e4cfbf95dbae12.zip" -OutFile C:\ls3\app.zip -UseBasicParsing
```
```powershell
Expand-Archive C:\ls3\app.zip C:\ls3
```
```powershell
Rename-Item "C:\ls3\LOTTO_STUDIO-3d24281eff6b62b349ae388fa4e4cfbf95dbae12" app
```
```powershell
py -3.12 -m venv C:\ls3\app\.venv
```
```powershell
C:\ls3\app\.venv\Scripts\python -m pip install --require-hashes -r C:\ls3\app\requirements.txt
```

## 步驟 2～4：本機核對（只讀資料、不連網、不傳送）
開始前把電腦設成不要自動睡眠。**每開一個新視窗，先貼下一行**；路徑換成**首輪驗收的資料目錄**（當時 `--data-dir` 後面那個），不要寫到任何公開處。

```powershell
$data = '<首輪資料目錄>'
```

確認選對了：下一行應列出 `draws_L.csv` 與 `draws_P.csv`。沒有就停下回報。

```powershell
Get-ChildItem "$data\observations" -Name
```

**步驟 2**（一行跑七項工具，最後加做缺彩種處理）：

```powershell
C:\ls3\app\.venv\Scripts\python -I -B C:\ls3\app\scripts\all_checks.py --data-dir $data
```

- 畫面依序顯示 `[1/8]`～`[8/8]`；中間可能很久沒有新輸出。
- 回傳「核對彙總」那一行起到最後的全部文字（含程式指紋與「總結」）。
- 「總結」後的意思：通過；有不符；無法執行；沒有資料或未全部核對；未完成或無法判定。**不論哪一種都照貼**。
- 缺彩種處理會把一個彩種的資料檔複製到系統暫存資料夾、結束即刪；出現「暫存資料夾未能刪除」時請自行清理暫存資料夾並回報。

**步驟 3**（全部判定完才顯示命中與檢定）：

```powershell
C:\ls3\app\.venv\Scripts\python -I -B C:\ls3\app\scripts\backtest_full.py --data-dir $data --state C:\ls3\state\backtest.json
```

- 想分段做：在行尾加 ` --minutes 60`（時間到就不再開始下一期）。出現「尚未完成」後，用**同一行**再跑即接續。
- 全部完成前請保留 `C:\ls3\state`，也不要更新或改動首輪資料目錄、不要換版本；否則會拒絕接續，回報即可。

**步驟 4**（可略過）：

```powershell
C:\ls3\app\.venv\Scripts\python -I -B C:\ls3\app\scripts\timing_check.py --data-dir $data --one-core
```

### 步驟 2 中斷或沒空時：改跑單項（由上而下）
只跑還沒有結果的項目；每項回傳它印出的文字。缺彩種處理（T-144 的另一半）只有步驟 2 會做，因此改跑單項不能結案 T-144。

研究核對（T-93；中斷後同一行續跑）：
```powershell
C:\ls3\app\.venv\Scripts\python -I -B C:\ls3\app\scripts\research_check.py --data-dir $data --state C:\ls3\state\research.json
```
指標獨立重算（T-95）：
```powershell
C:\ls3\app\.venv\Scripts\python -I -B C:\ls3\app\scripts\indicator_check.py --data-dir $data
```
遺漏期望值（T-144 的一半）：
```powershell
C:\ls3\app\.venv\Scripts\python -I -B C:\ls3\app\scripts\expectation_check.py --data-dir $data
```
回測自我核對（T-102 的一半）：
```powershell
C:\ls3\app\.venv\Scripts\python -I -B C:\ls3\app\scripts\backtest_full.py --data-dir $data --self-check 30
```
長回測分批對單次：
```powershell
C:\ls3\app\.venv\Scripts\python -I -B C:\ls3\app\scripts\long_run_check.py --data-dir $data
```
條件評級耗時：
```powershell
C:\ls3\app\.venv\Scripts\python -I -B C:\ls3\app\scripts\rating_timing.py --data-dir $data
```
選號耗時與記憶體：
```powershell
C:\ls3\app\.venv\Scripts\python -I -B C:\ls3\app\scripts\timing_check.py --data-dir $data
```

## 手機檢查（平日 19:00 後；先確認 APP 已是本次發布版）
第三批已於 2026-12-29 併入 `main`；雲端是否已重新部署未核實，看不到整組機率、逐注尾數等新項目時先回報。
手機須能載入私人資料；沒保存時可自願貼入**現有**權杖與金鑰一次（暫行作法，不算免憑證達標；不要為此新建）。不願意就只做手2，其餘記未驗。回報寫「正常」或一句話描述問題即可。

| 項 | 做什麼 | 回傳 |
|---|---|---|
| 手1 | 「資料健康」的結論、兩款最新期別、「最近同步時間（資料包建立）」；選號頁、歷史統計（含特別號／第二區）、有實購紀錄時的「我的購號」，缺期／過期／來源提示是否彼此一致；資料收合列展開與常顯註記是否讀得完整、不需左右滑動 | 正常或問題描述 |
| 手2 | 六頁逐一看：不需左右滑動、按鈕與欄位好按、底部列不擋內容；回測頁的長回測控制項與結果表也看一次 | 同上；異常附截圖 |
| 手3 | 兩款各按一次「產生號碼」 | 畫面上的「求解時間」、有無放寬；開啟到可操作大約幾秒 |
| 手4 | 「進階」各試一次：必選、排除、排除尾數、威力彩第二區排除、嚴格模式 | 每項「符合／不符」，不抄號碼 |
| 手5 | 「設定」按「把目前設定放進網址」（**不勾**必選／排除那一項）→ 加書籤 → 另一瀏覽器或裝置開啟 | 設定有無帶入；不要回傳網址 |
| 手6 | 「設定」→「這台裝置」開啟 → 產生並存入紀錄 → 重新整理 → 確認還原 → 關閉開關 | 正常或問題描述 |
| 手7 | 超過約 12 小時沒人使用後再開；依畫面喚醒 | 有無休眠畫面、喚醒大約多久、資料是否自動載入 |

「我的購號」只有實際買過彩券才驗，不虛構已購。T-58 的「APP 端版本回退」不在本包：要先由 L-A04 回退 `main`，屆時另行通知。

## 日期到才做
- **12-29 19:05 起**（已回報過就略過）：「資料健康」看威力彩的「每日來源最新期別（待年度檔核對）」那一列是否為 115000104（沒有這一列才看「最新期別」；缺期未補時「最新期別」停在年度檔的舊期，屬正常），以及「雲端：最近同步時間（資料包建立）」是否晚於 12-29 00:30。兩者都符合就回報時間即可；不符才在 20:15 後做 [一次收集定時執行的證據](nas/README.md#一次收集定時執行的證據)（唯讀；依該節只回傳到對話）。
- **2027-01-06**：先看「資料健康」的「資料是否過期」與「資料過期：…（開獎日…）」訊息；缺期清單按期號判定，看不到年底缺的期別，顯示 0 筆不代表已補齊。12 月的開獎仍未入庫時，確認資料集 72921 列出的 115 年官方年度檔是否已含 12 月；可取得且 NAS 排程仍抓不到，再依 [年度檔手動匯入](nas/README.md#年度檔手動匯入115-年nas-抓不到時d-030) 做（該節以真實年度檔尚未實跑；先告知 L-A04）。取不到就記缺期，不繞過網站的拒絕或限制。

## 回傳與安全
- 只貼**工具印出的彙總**到對話。不貼指令列（含資料目錄路徑）、安裝畫面全文或資料檔；安裝失敗時只貼錯誤那幾行並先刪掉路徑。
- 任何地方都不要貼權杖、金鑰、密碼、路徑、位址、帳號、開獎或選號號碼。
- 截圖不含網址列、權杖、金鑰；含號碼的畫面不放 GitHub。
- 自己保存：步驟 2～4 的輸出文字（存成文字檔）與 `C:\ls3\state`，留到 L-A07 核證完成。
