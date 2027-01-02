# NAS 永久儲存與更新工作（T-41、T-42）

**狀態：已在 Docker 20.10.3＋Compose 1.28.5 以虛構資料實跑檢查、安裝（含套件下載失敗後重跑）、升級、升級失敗與回復（虛構資料部分是 D-086 前的工程紀錄，不是驗收）；`a0283d9` 已在 NAS 實機安裝（2026-12-25，T-41），`befb076` 的升級、回復演練與加密發布已於 2026-12-26 實機通過（[核證](https://github.com/Wen-2027/LOTTO_STUDIO/issues/96#issuecomment-8087843199)；每日資料列尚未實傳）。** 本庫不含開獎資料；資料留在 NAS（D-031：僅私人保存與分析，不得散布）；唯一可傳出的是加密的開獎事實，條件見「發布加密資料包到私人庫」（D-068）。

## 隔離與安全
- 只使用一個專用共用資料夾（以下稱 `LOTTO_ROOT`，建議名稱 `LOTTO_STUDIO`），容器只掛它底下的 `code`、`data`、`deps`。
- 容器以編號 61041 執行，安裝前確認沒有任何 DSM 帳號使用它，因此不必另建帳號，也沒有其他資料夾的權限。
- 不開任何入站埠、不做 DSM 公網曝露、不掛 docker socket、不改 DSM 設定、不安裝套件；容器唯讀根檔案系統、移除 capabilities、上限 512 MB 記憶體與 128 程序，CPU 只設相對權重。
- 安裝程式只操作自己的 compose 專案 `lotto-studio-nas`，不停止、不刪除其他容器、映像或網路；安裝與回復演練前後比對其他容器：原有的（含停止中）都須仍在，執行中的不得停止、暫停或重啟；其他專案期間新增的只計數，不算失敗，也不需為此停工。每天 19:45～20:15（台北）拒絕執行。
- **安裝程式以 root 執行**，而共用資料夾可由你的帳號寫入（含掛載它的 Windows 上任何以你身分執行的程式）。因此主機端只在安裝、驗證、回復、變更發布設定時執行它，且先核對程式檔的雜湊；稽核摘要由指令帶入，不讀共用資料夾內的值；日常指令與每日監看一律在受限容器內執行，**不要把 `install.py` 排成 DSM 定時任務**。殘餘風險：核對後到啟動之間的極短空檔，以及能改寫共用資料夾者可換掉容器所用的程式或資料（仍受容器限制）。共用資料夾只給自己的帳號權限。
- compose 不限制對外連線。程式只請求自身白名單內的官方主機；啟用「發布」時另連 `api.github.com`；安裝時另需 Docker Hub 與 pypi.org。

## 目錄（皆由程式建立）
| 路徑 | 內容 | 權限 |
|---|---|---|
| `incoming` | 電腦端交付的程式碼與驗收資料快照（重送時舊的改名 `incoming-old.<時間>`，不自動刪除） | 由電腦寫入 |
| `code/<SHA>`、`current` | 各版原始碼；`current` 指向使用中的版本 | root，容器唯讀 |
| `config/nas.env`（`.previous`） | 使用中（前一版）的設定 | 只有 root 可讀 |
| `deps/<代碼>` | 各組 Python 套件 | 只有安裝時可寫 |
| `data` | 資料、快照 `releases/`、發布紀錄 `publish_state.json` | 只有容器可寫 |
| `seed-…` | 首次匯入的驗收資料原樣副本 | root，唯讀 |

## 一鍵執行（安裝以後的 NAS 作業，D-083）
**下面是樣板，不可直接執行**：三個 `<…>` 由 L-A04 隨稽核通過的版本填好交付，之後升級、重新發布、取回比對與定時執行的證據收集都用這一段。沒收到填好的區塊前不要使用，也不要照本文件各節的舊版本指示把 NAS 改回舊版。避開 19:15～20:15 與 00:15～04:30（台北），時段內不會開始；19:15 前請留一小時，拖過 19:45 時 NAS 端會停止動作，連自動回復也要等 20:15 後重貼。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = '<SHA>'; $digest = '<摘要>'; $pin = '<nas_run.py 雜湊>'; $more = @()
    $code = "C:\ls-nas\LOTTO_STUDIO-$sha\deploy\nas"
    try {
        if ("$sha $digest $pin" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        if ("$(py -3.12 -V)" -notlike 'Python 3.12*') { throw '找不到 Python 3.12' }
        Invoke-WebRequest "https://github.com/Wen-2027/LOTTO_STUDIO/archive/$sha.zip" -OutFile "$env:TEMP\ls.zip" -UseBasicParsing
        Expand-Archive "$env:TEMP\ls.zip" C:\ls-nas -Force -ErrorAction Stop
        if ((Get-FileHash $code\nas_run.py -ErrorAction Stop).Hash -ne $pin) { throw '程式雜湊不符' }
        if ("$(py -3.12 -I -B $code\nas_run.py --print-digest)" -ne $digest) { throw '程式碼摘要不符' }
        py -3.12 -I -B $code\owner_pc.py run --sha $sha --digest $digest @more
        if ($LASTEXITCODE) { throw "沒有全部完成（結束碼 $LASTEXITCODE）" }
        'ONE-KEY-OK'
    } catch { "停止：$_" }
}
```

- **要輸入的**（都不顯示、不儲存）：NAS 密碼兩次（`sudo` 一次、登入一次）、讀取權杖與金鑰各一次。登入與 `sudo` 是 NAS 分開的兩道驗證，且 Windows 的 SSH 不能代填；備份專用金鑰刻意只能取快照，不擴大它的權限。寫入權杖已在 NAS，不再詢問。同一版已比對過而 NAS 資料沒變時，重貼只問兩次 NAS 密碼。第一次另問 NAS 位址、埠、私人庫名，只存在電腦的 `C:\ls-nas\owner.json`。
- **依序**：前置與核對 → 傳送 → 升級（`$more = @('--drill')` 時加做一次退回再裝回）→ 重新發布 → 收集狀態 → 取回、解開並與 NAS 比對 SHA-256（解開的檔案隨即刪除）→ 報告。已完成的自動略過，可重貼。發布未啟用時不傳送；收到啟用通知才用 `$more = @('--publish-on')`，另依畫面輸入登入與 `sudo` 密碼、庫名、寫入權杖、金鑰，再登入一次。
- **失敗**：任一步失敗就停止。升級或驗證失敗時，NAS 自動回到執行前的版本並驗證；連回復也失敗時停止更新服務（不更新、不發布，資料不動），畫面與報告的「服務」寫明 `stopped`（或 `unknown`＝無法確認），此時不要重貼，直接回報。連線中斷時 NAS 端會自行做完，之後重貼即可。
- **報告**：存檔、複製到剪貼簿，並開啟已填好的 GitHub 新 Issue；看過後**按一次送出**，程式不會自動送出。**該 Issue 任何人都看得到。**報告只由固定欄位組成（步驟、結果、結束碼、版本、期數、最新期別日期、兩檔 SHA-256、時間、官方來源的主機名稱與 HTTP 狀態碼），不含密碼、位址、帳號、路徑、庫名、號碼與其他容器或任務的名稱（`容器` 一行只有原有者消失、異動與新增的數量）。其餘畫面文字只供自己看，不要貼到 GitHub。
- **定時執行的證據**：`更新` 是 NAS 最近四次更新（失敗時另列主機與 HTTP 狀態碼）、`每日` 是每日頁最近一次讀取，其後的 `L`、`P` 是由該頁入庫的筆數、最新期別日期與讀取時間（對照「每日來源」的讀取時點可看出是否由排程入庫）、`監看` 是 DSM 任務 `LOTTO_STUDIO_monitor` 的上次執行與結束碼（`no_answer`＝查詢指令失敗、`no_task`＝找不到任務、`bad_format`＝該值的格式無法解讀）、`監看指令` 是該任務的指令與「日常指令」的 `cli status` 完整前綴是否相符、`監看重跑` 是同一條指令當場再執行一次的結束碼（輸出沒有 `problems` 時記為失敗）、`備份工作` 與 `備份` 是電腦排程與備份紀錄（`更新` 只有四次，重試會把較早的定時紀錄擠掉：要查指定日期，用「[一次收集定時執行的證據](#一次收集定時執行的證據)」）；`每日` 的 `-` 表示還沒有；其他的 `-` 表示讀不到，請到 DSM「任務排程表」或「工作排程器」查看；時間末尾有 `Z` 的是 UTC，沒有的是當地時間。來源落後時監看的結束碼如實為 1。欄位齊全不等於驗收通過。

## 安裝（Owner 操作）
`<SHA>`、`<摘要>` 由 L-A04 隨稽核通過的版本提供。全程以 SSH／SCP 進行，不使用 SMB。密碼只在畫面提示時輸入，不要貼到對話或 GitHub。

**本文件每個 PowerShell 區塊都可在新開的視窗單獨貼上執行**：先把 `<…>` 換成實際值（位址、帳號等不要寫回本庫），不需其他視窗的變數。最後一行是該區塊的 `…-OK` 才繼續；出現「停止：」就不往下做，後續動作不會執行，視窗也不會關閉，排除後可重貼同一區塊或回報該行。

**1. 設定與寫入權限檢查**：先在 DSM「控制台 → 共用資料夾」建立 `LOTTO_STUDIO`（只給自己的帳號「可讀寫」，不勾選加密），「控制台 → 終端機」啟用 SSH。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $share = '/volume1/LOTTO_STUDIO'
    try {
        if ("$me $port" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        "PowerShell $($PSVersionTable.PSVersion)"; ssh -V
        $probe = "cd $share && { id; tar --version | head -n 1; ls -ld .; /usr/syno/bin/synoacltool -get $share; " + 'd=$(mktemp -d probe.XXXXXX) && echo x > $d/f && mv $d $d.ok && rm $d.ok/f && rmdir $d.ok && echo WRITE-OK; }'
        ssh -p $port $me $probe
        if ($LASTEXITCODE) { throw "連線或寫入權限檢查失敗（結束碼 $LASTEXITCODE）" }
        'PROBE-OK 請再核對上列 ACL'
    } catch { "停止：$_" }
}
```

預期 `WRITE-OK`（建立、改名、刪除一個暫存資料夾皆成功）與 `PROBE-OK`，且 ACL 清單中除自己與管理者群組外沒有其他可寫入者；否則先回報，不要繼續。出現 `Linux mode` 而 `ls -ld` 顯示其他人可寫時也一樣。

**2. 電腦端準備**：下載稽核版本、對驗收過的資料做快照、複製到電腦上的 `C:\ls-nas\send` 並逐檔核對。不重新下載開獎檔、不重新分析；原資料不變，只在資料目錄的 `releases` 內新增一份快照。`$data` 是驗收時 `--data-dir` 後面的路徑；升級時改成 `''`。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = '<SHA>'; $digest = '<摘要>'; $data = '<驗收資料目錄>'
    try {
        if ("$sha $digest $data" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        if ("$(py -3.12 -V)" -notlike 'Python 3.12*') { throw '找不到 Python 3.12' }
        if ($data -and -not (Test-Path $data)) { throw "找不到 $data" }
        Invoke-WebRequest "https://github.com/Wen-2027/LOTTO_STUDIO/archive/$sha.zip" -OutFile "$env:TEMP\ls.zip" -UseBasicParsing
        Expand-Archive "$env:TEMP\ls.zip" C:\ls-nas -Force -ErrorAction Stop
        New-Item -ItemType Directory -Force C:\ls-nas\send | Out-Null
        $more = @(if ($data) { '--data', $data })
        py -3.12 -I -B "C:\ls-nas\LOTTO_STUDIO-$sha\deploy\nas\owner_pc.py" prepare --nas C:\ls-nas\send --sha $sha --digest $digest @more
        if ($LASTEXITCODE) { throw "電腦端準備沒有完成（結束碼 $LASTEXITCODE）" }
        'PREPARE-OK'
    } catch { "停止：$_" }
}
```

預期「[3/3]」與 `PREPARE-OK`；下載失敗、摘要不符或資料目錄不對即停止。

**3. 傳送**：打包成一個檔、以 SCP 傳送；NAS 端先比對 SHA-256，相符才解開並換上，舊的 `incoming` 改名保留。`-O` 是新版 `scp` 才需要的舊協定參數（DSM 的 SFTP 看不到 `/volume1` 路徑），會自動判斷。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $share = '/volume1/LOTTO_STUDIO'
    try {
        if ("$me $port" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        if ("$(py -3.12 -V)" -notlike 'Python 3.12*') { throw '找不到 Python 3.12' }
        if (-not (Test-Path C:\ls-nas\send\incoming\handover.json)) { throw '步驟 2 尚未完成' }
        Push-Location C:\ls-nas\send
        try { py -3.12 -I -m tarfile -c ..\send.tar incoming } finally { Pop-Location }
        if ($LASTEXITCODE) { throw "打包失敗（結束碼 $LASTEXITCODE）" }
        $hash = (Get-FileHash C:\ls-nas\send.tar).Hash.ToLower()
        $usage = & { $ErrorActionPreference = 'Continue'; "$(scp 2>&1)" }
        $old = @(if ($usage -cmatch '\[-\w*O') { '-O' })
        scp @old -P $port C:\ls-nas\send.tar "${me}:$share/send.tar"
        if ($LASTEXITCODE) { throw "傳送失敗（結束碼 $LASTEXITCODE）" }
        $put = "cd $share && echo '$hash  send.tar' | sha256sum -c && " + 'n=$(mktemp -d incoming-new.XXXXXX) && tar -xmf send.tar -C $n && { [ ! -e incoming ] || mv incoming incoming-old.$(date +%Y%m%d%H%M%S); } && mv $n/incoming incoming && rmdir $n && rm send.tar && echo TRANSFER-OK'
        ssh -p $port $me $put
        if ($LASTEXITCODE) { throw "NAS 端核對或解開失敗（結束碼 $LASTEXITCODE）" }
        'SEND-OK'
    } catch { "停止：$_" }
}
```

預期輸入兩次密碼後印出 `TRANSFER-OK` 與 `SEND-OK`；打包、傳送或雜湊核對失敗即停止。失敗時 NAS 上可能留下 `incoming-new.*` 與 `send.tar`，電腦上則一直保留 `C:\ls-nas\send` 與 `send.tar`；都含資料快照副本，部署驗證完成後可自行移除。

**4. 前置檢查**（只讀取，不變更任何東西）。本步驟起的各區塊都先用電腦上已核對過的檔案比對 NAS 上的安裝程式，不符就不執行；`<SHA>` 須是步驟 3 最後傳送的版本。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = '<SHA>'; $digest = '<摘要>'; $do = "check $digest"
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $share = '/volume1/LOTTO_STUDIO'
    try {
        if ("$sha $me $port $do" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        $h1, $h2 = 'install.py', 'nas_run.py' | ForEach-Object {
            $file = "C:\ls-nas\LOTTO_STUDIO-$sha\deploy\nas\$_"
            if (-not (Test-Path $file)) { throw "找不到 $file，請先做步驟 2" }
            (Get-FileHash $file).Hash.ToLower()
        }
        ssh -t -p $port $me "cd $share/incoming/code/deploy/nas && printf '%s  %s\n' $h1 install.py $h2 nas_run.py | sha256sum -c && sudo python3 -I -B install.py $do"
        if ($LASTEXITCODE) { throw "NAS 端沒有完成，原因見上方（結束碼 $LASTEXITCODE）" }
        if ($do -eq 'verify') { 'VERIFY-OK' } else { 'CHECK-OK' }
    } catch { "停止：$_" }
}
```

預期 `CHECK-OK`；雜湊不符或任一檢查未通過即停止。

**5. 部署並驗證**（避開 19:15～20:15；會自動完成 10 個步驟）：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = '<SHA>'; $digest = '<摘要>'; $do = "install $digest"
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $share = '/volume1/LOTTO_STUDIO'
    try {
        if ("$sha $me $port $do" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        $h1, $h2 = 'install.py', 'nas_run.py' | ForEach-Object {
            $file = "C:\ls-nas\LOTTO_STUDIO-$sha\deploy\nas\$_"
            if (-not (Test-Path $file)) { throw "找不到 $file，請先做步驟 2" }
            (Get-FileHash $file).Hash.ToLower()
        }
        ssh -t -p $port $me "cd $share/incoming/code/deploy/nas && printf '%s  %s\n' $h1 install.py $h2 nas_run.py | sha256sum -c && sudo python3 -I -B install.py $do"
        if ($LASTEXITCODE) { throw "NAS 端沒有完成，原因見上方（結束碼 $LASTEXITCODE）" }
        'INSTALL-OK'
    } catch { "停止：$_" }
}
```

預期「完成。」與 `INSTALL-OK`；任一步驟失敗即停止。最後的期數應為**大樂透 2,191 期、威力彩 1,968 期**；不同就先停用並回報。驗證內容：程式碼摘要、容器內執行緒與套件、快照逐檔雜湊、還原演練、期數、`due`／`status`、容器設定（無連接埠、非 root、只掛本資料夾）、原有的其他容器未受影響（只印數量）。事後可隨時重做：把步驟 4 區塊的 `$do = "check $digest"` 改成 `$do = 'verify'` 再貼上。

**6. 回復**：回到前一版；沒有前一版時停止更新服務。上次安裝若在切換前失敗，則只確認原版本仍在執行，不會退版。是否需要執行，以失敗訊息的說明為準。資料一律保留。**`rollback` 是來回切換：成功一次後再貼會切回新版，不要重貼。**

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = '<SHA>'; $do = 'rollback'
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $share = '/volume1/LOTTO_STUDIO'
    try {
        if ("$sha $me $port" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        $h1, $h2 = 'install.py', 'nas_run.py' | ForEach-Object {
            $file = "C:\ls-nas\LOTTO_STUDIO-$sha\deploy\nas\$_"
            if (-not (Test-Path $file)) { throw "找不到 $file，請先做步驟 2" }
            (Get-FileHash $file).Hash.ToLower()
        }
        ssh -t -p $port $me "cd $share/incoming/code/deploy/nas && printf '%s  %s\n' $h1 install.py $h2 nas_run.py | sha256sum -c && sudo python3 -I -B install.py $do"
        if ($LASTEXITCODE) { throw "NAS 端沒有完成，原因見上方（結束碼 $LASTEXITCODE）" }
        'ROLLBACK-OK'
    } catch { "停止：$_" }
}
```

預期「完成。」與 `ROLLBACK-OK`；雜湊不符或回復失敗即停止。

- **升級**：用下節的「升級」區塊，不必逐步重做；「一鍵執行」核證後改用它。
- **失敗時**：程式停在失敗的步驟，不刪除資料；排除後重跑同一指令（已傳送的資料與已下載的映像會沿用；上次中斷留下、屬於本專案且已停止的一次性容器會自動移除）。需要協助時只回傳畫面上從 `停止：` 起的文字；不要回傳 `nas.env`、資料檔或密碼。
- **`a0283d9` 的已知缺失**：停在 [6/10] 且顯示 ``Couldn't find `docker` binary`` 時，把步驟 4～6 各區塊的 `sudo python3` 換成 `sudo env PATH=/var/packages/Docker/target/usr/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin python3` 再重跑步驟 5。後續版本已修正；升級到後續版本時用的是新版安裝程式（回復到 `a0283d9` 也是），不需替換。
- 首次安裝後的 `status` 會列 `never_ran` 與 `stale_…`，直到第一次更新成功。

### 升級（一次貼上）
**發布順序（T-31）**：升級到會傳送 `daily_halted` 或 `problems`（連結清單或新年度查詢失敗，T-216）的版本前，APP 必須**已經用認得該欄位（`src/lotto_studio/data/runs.py`）的新程式重新部署並確認**；只併入 `main` 不夠。執行中的 APP 仍是舊版時，來源一停止或查詢一失敗，APP 就整包拒收並丟掉已載入的資料。NAS 升級後，APP 與 `main` 都不可退回不認得所傳欄位的版本（`daily_halted`：`678c587` 或更早）。

等同步驟 2（`$data = ''`）、3、5（已含步驟 4 的檢查），既有資料不動。`$drill = $true` 時接著實測回復：退回前一版並驗證，再裝回新版並驗證；實測過一次後改成 `$false`。更新服務會重新啟動，進行中的更新會中斷：請避開 19:15～20:15 與 00:15～04:30（自動更新與重試）。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = '<SHA>'; $digest = '<摘要>'; $drill = $true
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $share = '/volume1/LOTTO_STUDIO'
    $code = "C:\ls-nas\LOTTO_STUDIO-$sha\deploy\nas"
    try {
        if ("$sha $digest $me $port" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        if ("$(py -3.12 -V)" -notlike 'Python 3.12*') { throw '找不到 Python 3.12' }
        Invoke-WebRequest "https://github.com/Wen-2027/LOTTO_STUDIO/archive/$sha.zip" -OutFile "$env:TEMP\ls.zip" -UseBasicParsing
        Expand-Archive "$env:TEMP\ls.zip" C:\ls-nas -Force -ErrorAction Stop
        New-Item -ItemType Directory -Force C:\ls-nas\send | Out-Null
        py -3.12 -I -B $code\owner_pc.py prepare --nas C:\ls-nas\send --sha $sha --digest $digest
        if ($LASTEXITCODE) { throw "電腦端準備沒有完成（結束碼 $LASTEXITCODE）" }
        Push-Location C:\ls-nas\send
        try { py -3.12 -I -m tarfile -c ..\send.tar incoming } finally { Pop-Location }
        if ($LASTEXITCODE) { throw "打包失敗（結束碼 $LASTEXITCODE）" }
        $hash, $h1, $h2 = 'C:\ls-nas\send.tar', "$code\install.py", "$code\nas_run.py" | ForEach-Object { (Get-FileHash $_ -ErrorAction Stop).Hash.ToLower() }
        $usage = & { $ErrorActionPreference = 'Continue'; "$(scp 2>&1)" }
        $old = @(if ($usage -cmatch '\[-\w*O') { '-O' })
        scp @old -P $port C:\ls-nas\send.tar "${me}:$share/send.tar"
        if ($LASTEXITCODE) { throw "傳送失敗（結束碼 $LASTEXITCODE）" }
        $put = "cd $share && echo '$hash  send.tar' | sha256sum -c && " + 'n=$(mktemp -d incoming-new.XXXXXX) && tar -xmf send.tar -C $n && { [ ! -e incoming ] || mv incoming incoming-old.$(date +%Y%m%d%H%M%S); } && mv $n/incoming incoming && rmdir $n && rm send.tar && echo TRANSFER-OK && cd incoming/code/deploy/nas'
        $do = "python3 -I -B install.py install $digest"
        if ($drill) { $do = "$do && python3 -I -B install.py rollback && $do" }
        ssh -t -p $port $me "$put && printf '%s  %s\n' $h1 install.py $h2 nas_run.py | sha256sum -c && sudo sh -c '$do'"
        if ($LASTEXITCODE) { throw "NAS 端沒有完成，原因見上方（結束碼 $LASTEXITCODE）" }
        'UPGRADE-OK'
    } catch { "停止：$_" }
}
```

輸入密碼三次（傳送、登入、`sudo`），約需數分鐘。預期 `TRANSFER-OK`、每一輪各有「完成。」（演練時共三輪，第二輪為「已回到前一版」），最後 `UPGRADE-OK`；任一輪失敗即停止，不做後面的，原因排除後重貼同一區塊。停在第二、三輪時，NAS 可能停在前一版，仍照常更新。**已啟用發布後的升級**若停在設定檔被其他帳號讀到，服務仍會繼續發布：先執行「[停止傳輸](#停止傳輸)」第 2 步的 `publish-off`，修正權限後再升級，不要只做 `rollback`。升級完成後發布不會自動恢復，需重做「NAS 設定」（`publish-on`）並再貼一次權杖與金鑰。

### 備料（選用，未部署）：`19951fd` → `f7217f9`
**選用；沒有 L-A04 的明確要求，不要貼下列任何區塊。** NAS 現行版本是 `19951fd`，那次升級已完成，不需重做；不升級也照常運作。L-A04 要求時，還須先有 L-A07 對 `f7217f9` 的 NAS 傳輸前重核（升級會自動重送資料包，D-068 第 9 點要求傳輸前先完成 L-A07 核證）。區塊 1 的 `$check` 要換成該重核留言網址，否則不會執行。先前備料的 `68e930d` 作廢：它沒有 T-146（不寫出未加密的部署檔），也沒有「損壞的原始檔不再卡住快照」的修正。

**未改指向 `main` `a090793`（T-31，2027-01-02 讀碼比對，NAS 未實測）**：`f7217f9` 到 `a090793`，`compose.yml` 相同；`requirements.txt` 只移動一段順序，NAS 取用的套件清單相同，`deps` 不重裝。停在 `19951fd` 或升到 `f7217f9` 都缺下列各項：

- 年度檔：`data.gov.tw` 清單取得失敗時改用已存清單並列 `index_failed`（拒絕、429、`Retry-After` 除外；舊版該次年度更新中止）。
- 監看與回報：新年度連結查詢失敗或逾 31 天未列，`status` 列 `new_year_*`（舊版只記在 `update_log.jsonl`）；啟用發布而發布紀錄缺少或讀不了時列 `publish_unknown`；手動 `--years` 也查新年度；清單與新年度的問題代碼隨資料包傳給 APP。
- 缺期：年底缺期超過 35 天仍列在 `due`／`status`（舊版在 116 年度檔匯入後不再列）。大樂透 115 年期數不足時，舊版仍會重抓該年度檔。
- 快照收手填的 `schedule_exceptions.json` 與 `daily_stop.json`。
- 其餘（`status`／`due` 每檔只讀一次、`nas_run.py`、`install.py`、快照、更新、資料包與發布程式重整）讀碼判斷行為不變。`daily.py` 的跨年續接修正（T-290）只由 APP 執行，不必升級 NAS。

對每期下載與入庫：每日頁的讀取規則與寫入內容三版相同（跨年首期按 1 月 1 日起算期號，讀碼預期照常）；cdn `robots.txt` 503 時三版的年度更新都整輪停止。**只有 `19951fd` 另有跨年風險**：116 年連結已列出、但該檔回 404、410 或不是可用 ZIP 時，它先抓 116 年就整輪停止，115 年檔（12 月缺期）也抓不到；`f7217f9` 已修正。

**現在不重新固定版本**：上列差異不改每日列與發布流程（資料包只多帶問題代碼），也解不了 503。L-A04 決定升級時，若原因是清單（不是 cdn）失敗或要 NAS 列出上述代碼，須改固定當時的 `main`（摘要與雜湊重算；`f7217f9` 尚無傳輸前重核紀錄，沒有可沿用的稽核）；只為 116 年單檔失敗，`f7217f9` 即可。升級前先確認雲端 APP 是最新版（見「升級」的發布順序）。

**NAS 上實際改變的行為**（依 `19951fd`、`68e930d`、`f7217f9` 三版差異，只列 NAS 上會執行的部分）：

`19951fd` → `68e930d`：
- `deploy/nas/nas_run.py`：01:45、07:30、13:00 沒有應讀期別時，也補送上次沒送出的資料包（舊版等到 00:30）。
- `data/download.py`、`data/update.py`、`scripts/data_cli.py`：單一年度檔 HTTP 404、410 或不是可用的 ZIP 時，其他年度照常。**`robots.txt` 或年度檔回 503 時仍整輪停止，升級解決不了。**

`68e930d` → `f7217f9` 另外增加：
- `scripts/data_cli.py`、`deploy/nas/install.py`（T-146）：即使 NAS 留有部署庫設定，發布也不再寫出未加密的部署檔，只印提示、照常送加密資料包；`install.py deploy-on` 改為拒絕。沒設定過部署庫的，發布內容不受影響。
- `data/snapshot.py`、`data/store.py`：損壞的原始檔若同一來源之後另存了完好版本，快照不收它（原地保留、記警告），不再因此停下；其他損壞（含每日頁的原始頁）仍停下。最新快照的檔案與清單不符時另建新快照，不回 `unchanged`。
- `data/download.py`、`data/store.py`：已存的年度檔損壞時，下次跑年度檔更新會重抓（舊版當作已有）；重存同一內容時覆寫損壞的副本。
- `data/store.py`、`data/update.py`、`data/provenance.py`：`manifest.jsonl` 寫到一半的行（例如斷電）只略過該行並記警告（舊版整份讀取失敗）；`manifest.jsonl`、`update_log.jsonl` 的下一筆另起一行；存檔改名前先同步到磁碟。
- `deploy/nas/nas_run.py`：01:45、07:30、13:00 的到期檢查逾時，只記 `due check failed`、不讀每日頁，照常發布（舊版該次中止、不發布）。
- `deploy/nas/install.py`：收集狀態時，更新紀錄讀不了的行記為 `unreadable`，不再因此中斷；提問時輸入中斷改為停止訊息。

不變與注意：
- compose、映像、套件（`requirements.txt`、`compose.yml` 相同，`deps` 不重裝）、排程時刻、資料包版本與內容格式（`publish.py`、`bundle.py`、`daily.py` 相同）。新增的研究、回測程式與 `bundle5.py` 會隨程式複製到 NAS，更新服務不執行。
- 更新服務以同一映像重建；舊版讀得到新版寫的資料。版本碼在發布比對內，升級後與回復後的下一次發布各會重送一次。
- 「年度檔手動匯入」的指令與步驟兩版相同，不必為它升級。
- `f7217f9` 的快照仍不含手填的 `schedule_exceptions.json` 與停讀檔 `daily_stop.json`（見「[備份](#備份)」）。

**時段**：平日 20:15～23:15（台北）開始；一鍵執行在 19:15～20:15 與 00:15～04:30 不會開始。先備好 NAS 密碼、讀取權杖、金鑰。

**1. 升級**（即「一鍵執行」填好本版；不加演練，回復已演練過）：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = 'f7217f92e18ee7ca2844c73ba104914c4198b28c'; $digest = '9b485fadf9e81ca63ea66b90a203b1e36b85e7194aa4dc702fb75eb615718069'; $pin = '955cb51fe2dd8cdedcc413fa65c186b7c33e2be2056fd0f3a5b48a13be42221e'
    $check = '<L-A07 重核 f7217f9 的留言網址>'
    $code = "C:\ls-nas\LOTTO_STUDIO-$sha\deploy\nas"
    try {
        if ("$check" -match '<') { throw '尚未取得 L-A07 重核，不要執行' }
        if ("$(py -3.12 -V)" -notlike 'Python 3.12*') { throw '找不到 Python 3.12' }
        Invoke-WebRequest "https://github.com/Wen-2027/LOTTO_STUDIO/archive/$sha.zip" -OutFile "$env:TEMP\ls.zip" -UseBasicParsing
        Expand-Archive "$env:TEMP\ls.zip" C:\ls-nas -Force -ErrorAction Stop
        if ((Get-FileHash $code\nas_run.py -ErrorAction Stop).Hash -ne $pin) { throw '程式雜湊不符' }
        if ("$(py -3.12 -I -B $code\nas_run.py --print-digest)" -ne $digest) { throw '程式碼摘要不符' }
        py -3.12 -I -B $code\owner_pc.py run --sha $sha --digest $digest
        if ($LASTEXITCODE) { throw "沒有全部完成（結束碼 $LASTEXITCODE）" }
        'ONE-KEY-OK'
    } catch { "停止：$_" }
}
```

預期 `ONE-KEY-OK`；報告的 `原版` 是 `19951fd…`、`現版` 是 `f7217f9…`，`升級`、`發布`、`取回`、`比對` 皆 `通過`，`L`、`P` 期數不少於升級前。
失敗時：出現「停止：」就回報該行。升級或驗證失敗會自動回到 `19951fd`；`服務` 為 `stopped`／`unknown` 時不要重貼；連線中斷可重貼。`現版` 已是 `f7217f9` 而發布、取回或比對失敗時，停在新版，回報後再決定是否回復。

**2. 差異驗證**（升級次日 20:15～23:15；唯讀，輸入登入與 `sudo` 密碼，可能問兩次）：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    try {
        $o = Get-Content C:\ls-nas\owner.json -Raw -ErrorAction Stop | ConvertFrom-Json
        ssh -t -p $o.port $o.ssh "readlink /volume1/LOTTO_STUDIO/current && sudo /usr/local/bin/docker logs --since 1s lotto-studio-nas_updater_1 >/dev/null 2>&1 && { sudo /usr/local/bin/docker logs -t --since 24h lotto-studio-nas_updater_1 2>&1 | grep -E 'daily page|unchanged|bytes|failed|FAILED|Error|sudo:|run finished'; echo == end; }"
        if ($LASTEXITCODE) { throw "沒有完成（結束碼 $LASTEXITCODE）" }
        'DELTA-COLLECTED'
    } catch { "停止：$_" }
}
```

預期第一行 `code/f7217f9…`；某次 `no read of the daily page is due` 的下一行出現 `"unchanged": 1`（舊版這裡沒有這一行），接著 `exit code 0`。改成含 `bytes` 表示補送了未送出的包。00:30 的 `nothing to fetch` 之後兩版都會發布，不算證據。整天沒有 `no read…` 行＝未驗到，隔日再看。出現「停止：」（密碼錯或讀不到容器紀錄）、`failed`／`FAILED`／`Error`／`sudo:`、或沒有 `== end`（即使印了 `DELTA-COLLECTED` 也算沒收到）：回傳輸出到對話，不貼 GitHub。年度檔單檔失敗要來源實際發生才驗得到（輸出 `download failed: <年>`），不製造情境。

**3. 回復到 `19951fd`**（升級成功後才發現問題時；自動回復已發生就不需要）：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = 'f7217f92e18ee7ca2844c73ba104914c4198b28c'; $code = "C:\ls-nas\LOTTO_STUDIO-$sha\deploy\nas"; $share = '/volume1/LOTTO_STUDIO'
    try {
        $o = Get-Content C:\ls-nas\owner.json -Raw -ErrorAction Stop | ConvertFrom-Json
        $h1, $h2 = 'install.py', 'nas_run.py' | ForEach-Object { (Get-FileHash "$code\$_" -ErrorAction Stop).Hash.ToLower() }
        ssh -t -p $o.port $o.ssh "cd $share/incoming/code/deploy/nas && [ `$(readlink $share/current) = code/$sha ] && printf '%s  %s\n' $h1 install.py $h2 nas_run.py | sha256sum -c && sudo python3 -I -B install.py rollback && readlink $share/current"
        if ($LASTEXITCODE) { throw "沒有回復（結束碼 $LASTEXITCODE）：現在不是 f7217f9，或原因見上方" }
        'ROLLBACK-OK'
    } catch { "停止：$_" }
}
```

預期「已回到前一版」、「完成。」、`code/19951fd…` 與 `ROLLBACK-OK`；資料不動。重貼不會再切回新版（已不是 `f7217f9` 即不執行）。失敗就回報輸出，不重試改指令。

**驗證程度**：摘要與雜湊由 `f7217f9` 的 `git archive` 匯出樹以 `nas_run.py --print-digest`、SHA-256 算出（同法重算 `68e930d` 與原備料值相同）；該匯出樹的 `prepare`（不帶資料）已在開發機實跑；行為差異依三版程式比對。GitHub 的 zip 下載、三個區塊的 PowerShell、SSH、`docker logs`、升級與回復**本次未實跑**。

## 排程（D-049，Owner 固定設定）
| 彩種 | 開獎（Asia/Taipei） | 自動更新 |
|---|---|---|
| 大樂透 | 週二、五 20:30 | 週三、六 00:30 |
| 威力彩 | 週一、四 20:30 | 週二、五 00:30 |

容器每天 00:30 醒來先做 `due` 檢查（01:45、07:30、13:00 另醒來，只在最新期仍缺時讀每日頁，見「每日來源」）：沒有應到期或缺期就不發任何請求；有登錄的加開日隔天、或有缺期時也會抓。開獎時間與週期是營運設定，**不代表官方出處已核實**，也不影響歷史資料的連續性判定。`LOTTO_DRAW_TIME`（預設 20:30）與 `LOTTO_DELAY_HOURS`（預設 4）可覆寫。摘要值只能擋「版本放錯或被改動」，擋不住同時能改程式與設定的人。

### 延期、停開、臨時加開
在 `LOTTO_ROOT/data/schedule_exceptions.json` 填公告日期（延期＝原日期停開＋新日期加開），下次檢查即生效；格式錯誤時 `due` 失敗、排程照常更新。`data` 只有容器可寫，檔案總管改不了，請在 SSH 內執行（整檔覆寫，先保留既有日期）：

```bash
echo '{"L": {"added": ["2027-02-05"], "cancelled": []}, "P": {"added": [], "cancelled": []}}' | sudo tee /volume1/LOTTO_STUDIO/data/schedule_exceptions.json
```

## 匯入、逾期與重試
- 年度檔的成員名與欄位已內建，下載後直接匯入；`LOTTO_IMPORT_PLAN` 只在要覆寫時才設。
- 更新後依版本化開獎日程比對應有的開獎日（開獎時間＋延遲，Asia/Taipei），逾期未取得者標 `STALE`。官方日程未核實的日子依上表固定週期判定應到期，並保留 `SCHEDULE_UNVERIFIED` 標記（清單見 `overdue_by_owner_setting`）。
- 使用「每日來源」時不做下列每小時重試，讀取時點見該節。否則，只有「24 小時內剛到期」的期別仍缺時才重試：預設最多 3 次、間隔 60 分鐘。只有「間隔＋三個指令逾時上限（`LOTTO_RUN_TIMEOUT`）」仍早於下次排程時才啟動重試。
- 不重試：401、403、451、robots.txt 拒絕、429 限流，以及伺服器用 `Retry-After` 要求等候超過重試間隔（或格式無法解讀）。
- 暫停年度檔與國庫署的請求（寫入 `data/request_hold.json`，重啟後仍有效；跨年查詢國庫署遭拒時，同一次執行仍會讀另一主機的既有年度，結束後才暫停；期間 `update` 與 `--once` 不請求這些主機，回結束碼 2；每日來源另計，仍照自己的時點讀取，同次讀成時結束碼為 4、讀取失敗時為 1）：
  - 401、403、451：停到下一個開獎期別到期（任一彩種的下一個應開獎日＋延遲）。
  - `Retry-After`：依要求的時間等滿（超過一天也一樣）；格式無法解讀時比照上列拒絕。
  - 429、5xx 未帶 `Retry-After`：不暫停，隔日排程照常請求。
  - 確認可提早恢復時，刪除該檔即可；檔案損毀時也不發請求，需刪除。手動的 `index`、`years`、`probe` 也受此檔限制，遭拒時同樣寫入暫停。
- 某個年度檔抓不到（HTTP 404、410，或回應不是可用的 ZIP）時，其他年度照常下載與匯入；該次在 `update_log.jsonl` 記為 `failed`、結束碼 4。拒絕、限流、要求等候、伺服器錯誤與連線錯誤仍整輪停止（需含此修正的版本；較舊版本任一檔失敗即整輪停止）。
- 某個年度檔匯不進來時，其他年度照常匯入並建立快照；`update` 回結束碼 4，失敗的年度、彩種與原因寫在輸出與 `update_log.jsonl`（狀態 `partial`）。這些年度不會只因缺資料而每天重抓；修正後可用 `years --years <年> --refresh <年>` 手動重抓。
- 若實測發現來源是月更，可把 `LOTTO_RETRY_MAX` 設為 0（執行含每日來源的版本時，年度檔已不每小時重試，此值沒有作用）。

### 每次執行最多請求幾次（靜態核對 `next` 程式，非實測）
- 年度檔（`update` 不帶 `--retry`）：data.gov.tw 清單 1 次；清單尚未列當年時，國庫署 `robots.txt` 與當年連結各 1 次；本次處理的連結涉及的每台主機 `robots.txt` 各 1 次；沒存過或要重抓的年度 ZIP 各 1 次（至少最新一年，首次最多為清單全部年度）。每個網址只試一次，主機轉址另計（只跟到白名單主機）。不跨次沿用：下次執行清單、`robots.txt`、最新年度檔都重新請求。
- 每日頁：`robots.txt` 與結果頁共最多 2 次，不跟隨轉址；每期最多讀 4 次，即最多 8 次請求。
- 排程（使用每日來源時）：`due` 不回「可重試」，年度檔每個排程日最多執行一次（有到期、缺期或待年度檔確認，或 `due` 檢查本身失敗）；其餘三個時點只讀每日頁。停用每日來源時，年度檔最多執行 1＋`LOTTO_RETRY_MAX`（預設 3、上限 6）次。
- 手動：`--once` 等於一次完整執行（不重試）；`--daily` 只讀每日頁；`index`、`years` 每個網址遇暫時性錯誤最多試 3 次，`probe` 1 次。
- 暫停中（`request_hold.json`）不發年度檔與國庫署請求；每日頁另由 `daily_stop.json` 與要求等候的時間控制。發布到 `api.github.com` 的請求不計在內。
- 19951fd 版本的次數上限相同；差別是手動指定年度時不查國庫署、清單抓不到時不改用已存清單、任一年度檔失敗即整輪停止。

### 年度檔手動匯入（115 年，NAS 抓不到時；D-030）
只在 NAS 的排程抓不到、而 Owner 用瀏覽器下載得到**含 12 月**的 115 年檔時使用。只登記檔案不夠：`cdn.taiwanlottery.com.tw` 的 `robots.txt` 讀不到時，排程在讀它那一步就中止，不會去匯入已登記的檔案，所以要照下列步驟直接匯入。**驗證程度**：指令參數與失敗時的停止已在空資料目錄實跑；`docker exec`、`sudo`、以真實年度檔登記與匯入、快照、發布成功**未實跑**。

1. 以瀏覽器下載資料集 72921 所列的 115 年檔（檔名 `2026.zip`），存成同名，用 DSM File Station 上傳到 `LOTTO_ROOT` 最上層。
2. 在本庫 Issue 留一則交付紀錄（不附檔案、不寫號碼），複製該留言的網址。
3. 在 SSH 內執行（避開 19:45～20:15 與 00:15～04:30）。資料夾不同時改第一行的路徑；第二行的 `<交付留言網址>` 換成步驟 2 的網址：

```bash
sudo /usr/local/bin/docker exec -i lotto-studio-nas_updater_1 sh -c 'cat > /tmp/2026.zip' < /volume1/LOTTO_STUDIO/2026.zip
sudo /usr/local/bin/docker exec -i lotto-studio-nas_updater_1 /deps/venv/bin/python -I -B - '<交付留言網址>' <<'PY'
import fnmatch, hashlib, json, subprocess, sys
sys.path.insert(0, "/app/src")
from lotto_studio.data.archive import read_members
from lotto_studio.data.layout import DATE_FORMAT, LAYOUT
cli = [sys.executable, "-I", "-B", "/app/scripts/data_cli.py", "--data-dir", "/data"]
path = "/tmp/2026.zip"
url = "https://cdn.taiwanlottery.com.tw/app/FilesForDownload/Download/LottoResult/2026.zip"
with open(path, "rb") as handle:
    raw = handle.read()
members, digest, found = read_members(raw), hashlib.sha256(raw).hexdigest(), {}
for game, (pattern, mapping) in LAYOUT.items():
    names = [name for name in members if fnmatch.fnmatchcase(name, pattern)]
    if len(names) != 1:
        sys.exit(f"{game}: ZIP 內符合的檔案有 {len(names)} 個，不匯入")
    found[game] = names[0]
    with open(f"/tmp/{game}.json", "w", encoding="utf-8") as out:
        json.dump(mapping, out)

def step(*args):
    if subprocess.run([*cli, *args]).returncode:
        sys.exit(f"停止：{args[0]} 沒有成功")

step("register", "--zip", path, "--url", url, "--owner-supplied", "--decision", sys.argv[1])
for game, member in found.items():
    step("import", "--game", game, "--archive", digest, "--member", member,
         "--mapping", f"/tmp/{game}.json", "--date-format", DATE_FORMAT)
step("snapshot")
step("publish", "--github")
print("IMPORT-OK")
PY
```

4. 預期最後一行 `IMPORT-OK`。出現「停止：」或其他錯誤就回報該行，不重試改參數；停在 `publish` 時匯入與快照已完成，下次更新會再送。
5. 用「日常指令」的 `cli due` 核對：`awaiting_yearly` 與 12 月的 `overdue` 應已清空（1 月新期另計）。仍有 12 月日期表示該檔不含那些期別。
6. 清除暫存：`sudo /usr/local/bin/docker exec lotto-studio-nas_updater_1 rm /tmp/2026.zip`，並刪除 `LOTTO_ROOT` 最上層的 `2026.zip`。

### 每日來源（發行機構結果頁；NAS `19951fd` 已含，**定時自動取得與入庫尚未驗收**）
`update` 每次先讀每日結果頁、再處理年度檔，任一失敗不擋另一個；只有一方成功時結束碼 4，仍建立快照。
- 期別到期後讀一次；頁面尚未更新視同失敗，兩者合計至多再試 3 次（每期觸發至多 4 次讀取，兩彩種各自計次；窗口重疊時，同一頁仍可能因另一彩種再被讀）、間隔至少 60 分鐘，不受 `LOTTO_RETRY_*` 影響。漏讀的期別在該彩種下一期開獎前仍會於之後的時點補讀。手動讀一次：`nas_run.py --daily`（同樣的限制與停止規則）。每次請求前先記一筆 `started`，寫不進紀錄就不讀；來源以 `Retry-After` 要求的等待跨期別仍有效；不跟隨任何轉址。
- 讀取時點為 00:30、01:45、07:30、13:00（到期後 0、1.25、7、12.5 小時），後三次只讀每日頁，不請求年度檔。頁面何時更新未核實，**最新期可能到隔日 13:00 才入庫**；在那之前 `status` 不把「尚未更新」列為問題，四次用完才列。容器重啟後依 `daily_log.jsonl` 接續，不多讀。
- 結果寫在 `data/daily_log.jsonl`，含主機名稱、頁面最後修改時間（`page_modified`，UTC）與結果：`started`（已送出請求；沒有下一筆結果表示中途中斷，仍計次）、`ok`、`not_updated`（頁面還沒有該期）、`failed`、`stopped`。年度檔仍記在 `update_log.jsonl`，失敗原因也含主機名稱。
- 遭拒絕、限流、轉址、出現條款或權利字樣、版面或期別不符時寫入 `data/daily_stop.json` 並停止，重啟後仍有效；該檔寫不進去時以紀錄的 `stopped` 為準。`cli status` 列 `daily_stopped`，資料健康頁也會顯示。先看原因：`sudo /usr/local/bin/docker exec lotto-studio-nas_updater_1 cat /data/daily_stop.json`，確認可以恢復後才執行 `cli daily-resume`。臨時加開、停開造成的期別不符，先登錄上面的公告日期再解除。條款或禁止字樣須先交 L-A07 判定，不自行解除。解除後雲端健康頁到下一次發布（00:30）才清除「已停止」；要立即更新：`sudo /usr/local/bin/docker exec lotto-studio-nas_updater_1 /deps/venv/bin/python -I -B /app/scripts/data_cli.py --data-dir /data publish --github`。
- 只由每日來源取得的期別列在 `due` 的 `awaiting_yearly`，等年度檔核對。`status` 出現 `daily_mismatch_L` 或 `daily_mismatch_P` 表示兩來源不符：每日來源那一列已隔離、不採用，年度檔資料與發布照常；年度檔日後更正為相同內容時自動解除。
- `daily_skipped_L_…`（或 `P`）：每日資料檔損壞（`unreadable`）、過大（`size`）或含其他來源（`source`），已略過該檔，年度檔照常使用；期間不再讀每日頁；欄位或雜湊損壞時快照驗證也不會通過（升級、`verify`、電腦備份會停下，一鍵執行會回到原版本並顯示要移走的檔案）。把 `data/daily/draws_L.csv` 移走即恢復，缺少的期別由年度檔補回。`daily_unreadable`：`daily_log.jsonl` 無法讀取，排除前不讀每日頁。
- **權利人主張權利時的下架**：
  1. 立即停止請求：`sudo touch /volume1/LOTTO_STUDIO/data/daily_stop.json`（資料夾不同時改成實際路徑），不執行 `daily-resume`，並通知 L-A04。
  2. L-A04 發布把 `quality.SOURCES` 中 `ctbc:result-page` 的 `download_confirmed` 改為 `False` 的版本，照「升級」安裝：不再請求，**已存的每日列也不再用於統計、回測、畫面與缺期判定**，那些期別改列為未入庫，等年度檔補回；下一次發布的資料包也不再含每日資料檔。
  3. 要刪除已存內容時，刪除 NAS 的 `data/daily/`、`data/raw/` 內 `manifest.jsonl` 記為 `ctbc:result-page` 的檔案，以及含有它們的快照與電腦備份；已發布過的加密資料包留在私人庫的 git 歷史，須刪除該庫後重建。先由 L-A07 確認範圍；刪除無法復原。

### 缺期由哪一層補（T-233）
每日來源的列**跨次累積**：`daily/draws_*.csv` 每讀到新期別就併入、不覆蓋舊列，整檔進快照與加密資料包；APP「資料健康」頁列出每一筆待核對期別與是否納入（需含本修正的 APP；NAS 不必升級）。與年度檔不連續的列保存但不進統計與回測，缺口補齊、連續後自動納入。

| 層 | 能合法補回 | 觸發 | 阻塞 → 解除條件 |
|---|---|---|---|
| 年度檔（資料集 72921 所連 ZIP） | 該年檔案內含的全部缺期；現行缺期須檔案含 12 月 | 00:30 排程（有到期或缺期）；`nas_run.py --once` | cdn 主機回 503（含 `robots.txt`；最近查得 2026-12-27，12-29 當次失敗原因未取證），檔案是否含 12 月未核實 → 主機正常回應且檔案含 12 月；2027-01-06 查 |
| 國庫署 API（`gaze.nta.gov.tw`） | 不補任何期別，只給某年度檔的下載連結 | 平台清單未列當年度時（2027-01-01 起）由 `update` 查詢 | 連結仍指向同一 cdn 主機，解除條件同上 |
| 每日來源 | 只有各彩種頁面當下那一期（下一期開獎前）；**目前缺期補不了** | 到期後 00:30、01:45、07:30、13:00；`nas_run.py --daily` | 已下架的期別無法回讀；`daily_stop.json` 停讀 → 人工查明後 `daily-resume` |
| Owner 手動匯入年度檔（D-030） | 同年度檔 | Owner 用瀏覽器下載、上傳 NAS，照「年度檔手動匯入」 | 須有含 12 月的 115 年檔（目前未核實）→ 排程仍取不到而 Owner 下載得到時 |
| 備份、快照、加密資料包還原 | 只有曾經存下的期別（含每日列）；**從未入庫的缺期補不了** | 資料遺失或損壞時 `restore`／`unpack` | 不解缺期 |

其他網站、歷史查詢端點與第三方來源未核准（[ARCHITECTURE](../../ARCHITECTURE.md) 第 4 節），不列為補法；取不到的期別照標缺期。

## 日常指令
在 SSH 內執行（避開 19:45～20:15；更新服務須在執行中）。下表的 `cli` 代表這個前綴：

```bash
sudo /usr/local/bin/docker exec lotto-studio-nas_updater_1 /deps/venv/bin/python -I -B /app/scripts/data_cli.py --data-dir /data
```

| 目的 | 指令 |
|---|---|
| 立即更新並快照（不重試；會連官方來源） | `sudo /usr/local/bin/docker exec lotto-studio-nas_updater_1 /deps/venv/bin/python -I -B /app/deploy/nas/nas_run.py --once` |
| 只讀每日頁並發布（有應讀期別才讀） | `sudo /usr/local/bin/docker exec lotto-studio-nas_updater_1 /deps/venv/bin/python -I -B /app/deploy/nas/nas_run.py --daily` |
| 查逾期開獎日 | `cli due` |
| 來源連線測試（不下載號碼、不存檔；國庫署先讀 robots） | `cli probe` |
| 監看（有問題時結束碼 1） | `cli status` |
| 完整驗證（含還原演練） | 安裝步驟 5 所列的 `verify` |
| 還原到新的空目錄 | `cli restore --snapshot /data/releases/<時間戳> --to /data/restore-<日期>` |

`cli snapshot` 會印出 `sums_sha256`；另外記下它，驗證時加 `--expect <值>` 才能發現清單連同檔案一起被改。首次更新時，Owner 已交付的年度不會重新下載，只抓索引、`robots.txt` 與當年度檔。跨年後平台索引尚未列出新年度時，另向國庫署查一次該年度連結；既有年度照常更新（含此修正的版本：手動指定 `--years` 的更新也查）。查詢失敗，或元旦過 31 天仍查不到時，`cli status` 列 `new_year_failed`、`new_year_unlisted`，資料健康頁也顯示；31 天內尚未列出只在紀錄的 `new_year` 註明。平台索引取得失敗時（來源拒絕或要求暫緩除外，仍整次停止）改用先前存下的連結清單，`cli status` 列 `index_failed`、資料健康頁也顯示；沒有存過清單時整次失敗。

## 每日監看
`status` 在最近一次更新不是 `ok`、或有逾期超過一天的期別時回結束碼 1，不對外發送任何訊息。更新服務沒在執行時指令同樣失敗。發布啟用而 `publish_state.json` 缺少或讀不了時列 `publish_unknown`（含此修正的版本；`19951fd` 把它當作已送出，**沒有 `publish_failed` 不代表已發布**）。以 DSM「任務排程表」用 root 每天 08:00 執行上表的 `cli status`（完整前綴，不加 `sudo`；程式只在容器內執行）；2026-12-25 實機建立並執行過一次，結束碼如實為 1。不使用電子郵件通知（Owner 取消，D-073）：請由 DSM 的執行結果或自行執行 `cli status` 查看。`docker exec` 本身失敗也回 1，要看輸出才能分辨。輸出的 `observations_sha256` 與資料健康頁的「資料檔 SHA-256」相同，即表示頁面的期別與號碼和 NAS 一致。

### 一次收集定時執行的證據
唯讀：不更新、不備份、不改設定。在電腦的 PowerShell 執行，避開 19:15～20:15；備份排程跑完後再做。NAS 部分會詢問 SSH 密碼與 `sudo` 密碼（提示字是 `sudo:`，不帶帳號；輸入時不顯示）。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $to = 'C:\LOTTO_BACKUP'; $name = 'LOTTO_STUDIO_backup'
    $days = '2026-12-29:2026-12-30 2027-01-01:2027-01-02'
    $exec = 'sudo /usr/local/bin/docker exec lotto-studio-nas_updater_1'
    $cli = "$exec /deps/venv/bin/python -I -B /app/scripts/data_cli.py --data-dir /data"
    $nas = @(
        "set -f; IFS=; bad=0; lost=; inc() { bad=4; echo INCOMPLETE `$1; lost=`$lost' '`$1';'; };"
        "export SUDO_PROMPT=sudo:; sudo true || { echo INCOMPLETE sudo NV=denied; exit 3; };"
        "$exec true || { echo INCOMPLETE container NV=error; exit 3; };"
        "chk() { printf '%s\n' `$out; case `$rc:`$out in 0:?*) ;; *) inc `$1' exit='`$rc;; esac; };"
        "echo == status; out=`$($cli status); rc=`$?; printf '%s\n' `$out; echo exit=`$rc; st=`$out; src=`$rc;"
        "case `$rc:`$out in [01]:*problems*) ;; *) inc status' exit='`$rc;; esac;"
        "pick() { echo == `$1; out=`$($exec cat /data/`$1.jsonl 2>/dev/null); rc=`$?; why=;"
        "case `$rc:`$out in 0:) why=empty;; 0:*) ;; *) why=error;"
        "case `$($exec cat /data/`$1.jsonl 2>&1 >/dev/null) in *ermission?denied*) why=denied;; esac;; esac;"
        "case `$why in ?*) inc `$1' exit='`$rc' NV='`$why; return;; esac;"
        "rows=`$(printf '%s\n' `$out | sed"
        "-e '/^{.at.: .[0-9T:+.Z-]*., .status.: .[a-z_]*.[,}].*}`$/!s/.*/unreadable/'"
        "-e 's/^{.at.: .\([0-9T:+.Z-]*\)., .status.: .\([a-z_]*\)./\1 \2|/'"
        "-e 's/|.*.stored.: \[\(\(.[LP].[, ]*\)*\)\].*/ stored=\1/' -e 's/|.*.stored.:.*/ stored=?/'"
        "-e 's/|.*.for.: {\(\(.[LP].: .[0-9-]*.[, ]*\)*\)}.*/ for=\1/' -e 's/|.*.for.:.*/ for=?/'"
        "-e 's/|.*HTTP \([0-9][0-9][0-9]\).*/ HTTP=\1/'"
        "-e 's/|.*//' -e 's/[^ 0-9A-Za-z_:,=?+.-]//g');"
        "new=`$(printf '%s\n' `$rows | sed -n '/^2/p' | tail -n 1 | sed 's/ .*//');"
        "case `$new in '') inc `$1' exit=0 NV=unreadable'; return;; esac;"
        "echo newest=`$new;"
        "case `$rows in *unreadable*) echo unreadable_rows=`$(printf '%s\n' `$rows | grep -c unreadable);; esac;"
        "for d in $days; do a=`${d%:*}; b=`${d#*:};"
        "hit=`$(printf '%s\n' `$rows | grep `$2 -E -e '^('`$a'T(1[6-9]|2)|'`$b'T(0|1[0-5]))| for=.*'`$a);"
        "case `$? in [01]) ;; *) inc `$1' target='`$a' NV=error'; continue;; esac;"
        "case `$hit in ?*) echo target=`$a; printf '%s\n' `$hit | sed '/^--/d' | sed -n -e 1,12p -e '13s/.*/truncated/p';;"
        "*) case `$rows in *unreadable*) echo target=`$a NV=unreadable; continue;; esac;"
        "if [ `$(printf %s `$new | tr -dc 0-9 | cut -c1-10) -lt `$(printf %s `$a | tr -dc 0-9)16 ];"
        "then echo target=`$a NV=stale; else echo target=`$a none; fi;; esac; done; };"
        "pub=NV;"
        "echo == publish; out=`$($exec printenv LOTTO_STUDIO_BUNDLE_REPO); rc=`$?;"
        "case `$rc:`$out in 0:) pub=off; echo publishing=off;;"
        "0:*) out=`$($exec cat /data/publish_state.json); rc=`$?; chk publish_state;"
        "pub=`$(printf '%s\n' `$out | sed -n -e 's/.*.ok.: true[,}].*/true/p' -e 's/.*.ok.: false[,}].*/false/p');"
        "out=`$($exec date -u -r /data/publish_state.json); rc=`$?; chk publish_time;"
        "case `$rc:`$pub in 0:?*) pub=`$pub' at='`$(printf %s `$out | tr -cd '0-9A-Za-z: ');; *) pub=NV;; esac;;"
        "*) inc publish' exit='`$rc;; esac;"
        "echo == dsm; out=`$(sudo /usr/syno/bin/synoschedtask --get); rc=`$?;"
        "if [ `$rc = 0 ]; then out=`$(printf '%s\n' `$out | sed -n '/LOTTO_STUDIO_monitor/,/Status/p' | head -n 15);"
        "case `$out in ?*) printf '%s\n' `$out;; *) echo dsm=NV none;; esac;"
        "else echo dsm=NV error exit=`$rc; fi;"
        "echo == share; v=`$(printf '%s\n' `$st | sed -n"
        "'s/^{.problems.: \(\[[^]]*\]\).*/problems=\1/p' | tr -cd '0-9A-Za-z_=[], '); case `$v in '') v=NV;; esac; echo status exit=`$src `$v;"
        "for g in L P; do v=`$(printf '%s\n' `$st | sed -n -e 's/^.*, .games.: {//' -e 's/, .daily.: .*//'"
        "-e 's/^.*.'`$g'.: {\([^}]*\)}.*/\1/' -e 's/^.*.checked.: \(\[[^]]*\]\).* .overdue.: \(\[[^]]*\]\).*"
        ".awaiting_yearly.: \(\[[^]]*\]\).*/checked=\1 overdue=\2 awaiting_yearly=\3/p'"
        "| tr -cd '0-9a-z_=[], -'); case `$v in '') v=NV;; esac; echo `$g `$v; done;"
        "echo publish=`$pub;"
        "pick update_log; pick daily_log -A1;"
        "case `$lost in ?*) lost=' INCOMPLETE:'`$lost;; esac; echo == end exit=`$bad`$lost; exit `$bad"
    ) -join ' '
    try {
        if ("$me $port" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        $miss = @()
        '== windows'
        Get-ScheduledTask $name -ErrorAction Stop | Get-ScheduledTaskInfo -ErrorAction Stop | Format-List LastRunTime, LastTaskResult, NextRunTime | Out-Host
        foreach ($f in 'backup_task.log', 'backup_log.jsonl') {
            $lines = Get-Content "$to\$f" -Encoding UTF8 -Tail 20
            if ($lines) { $lines } else { $miss += $f; "INCOMPLETE $f" }
        }
        ssh -t -p $port $me $nas
        if ($LASTEXITCODE) { $miss += "NAS 結束碼 $LASTEXITCODE" }
        if ($miss) { throw "收集不完整（$($miss -join '、')）" }
        "COLLECT-OK 已收集，尚未判定 $((Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm', [cultureinfo]::InvariantCulture)) UTC"
    } catch { "停止：$_" }
}
```

`COLLECT-OK` 只表示必要段落都讀到，不是驗收通過。**只有 `== share` 到 `== end …` 那一段可以整段貼到對話**（只印代碼、日期、時間與狀態字）；其餘輸出含位址、路徑等，留在自己的電腦，不貼到對話或 GitHub。用法見 [實機指令包 B](../owner_run.md)。

- 不完整時不印 `COLLECT-OK`，改印「停止：」。結束碼 3＝還沒讀任何紀錄就停：`INCOMPLETE sudo NV=denied`（`sudo` 不允許）或 `INCOMPLETE container NV=error`（Docker 或容器指令失敗）；4＝有必要段落讀不到、空白或指令失敗，輸出中有 `INCOMPLETE <段名> exit=<碼>`（兩份紀錄另加 `NV=`），其他段照常印；255＝SSH 本身失敗。電腦的兩份日誌空白印 `INCOMPLETE <檔名>`，不存在則直接停止。
- `== status` 的 `exit=1` 是健康告警（例如來源落後），仍算讀到；須同時有含 `problems` 的 JSON，其他結束碼或沒有 JSON＝不完整。
- `== update_log`、`== daily_log`：兩份紀錄整份在 NAS 端讀一次（失敗時再讀一次，只為判斷原因）、挑列，只印 `at`、`status`，以及有才印的 `for`、`stored`、`HTTP=<碼>`；紀錄裡其他文字（主機名稱、錯誤訊息、期數、雜湊）不印；`for=?`、`stored=?` 表示有這個欄位但認不出寫法，視為 NV。`newest=` 是最新一筆的 `at`；`unreadable_rows=` 是認不出的列數。
- `== share` 的前幾行取自前面已讀到的 `== status` 與 `== publish`，不另外讀取：問題代碼、兩彩種的 `checked`（核對起訖）、`overdue`、`awaiting_yearly`，以及 `publish=`（`true at=<UTC>`、`false at=<UTC>`、`off`）；認不出寫法印 `NV`。末行 `== end` 帶結束碼與全部 `INCOMPLETE` 段名。
- 目標日由區塊第二行的 `$days` 指定（每組「當天:隔天」）。`target=<日期>` 下是 `at` 落在當天 16:00Z～隔天 15:59Z（台北隔天整天）的列；`daily_log` 另收 `for` 含該日的較晚讀取，並帶下一列。每個目標日最多 12 列，超過印 `truncated`：最後一筆 `started` 的結果列可能就在被截的部分。有 `truncated` 或 `unreadable_rows=` 時，只認印得出、配得起來的事件，不推定其他事件沒有發生或沒有入庫；缺結果的那筆記 NV。
- 沒有列時分五種，不互相代替：
  - `target=<日期> none`（沒有事件）：紀錄讀得到、最新一筆不早於時窗起點，每一列都認得出，但沒有目標列。不能單憑這行判定排程沒跑。
  - `target=<日期> NV=stale`（資料過舊）：最新一筆早於時窗起點。可能是時間未到、那段時間沒有寫紀錄（含沒有到期期別），或排程停了，這裡分不出。
  - `target=<日期> NV=unreadable`（無法判定）：沒有認得出的目標列，但紀錄裡有認不出的列。
  - `NV=denied`（沒有權限）：`sudo` 或紀錄檔不准讀。
  - `NV=error`、`NV=empty`、`NV=unreadable`（執行或讀取失敗）：指令失敗（含檔案不存在，看 `exit=`）、檔案空白、沒有一列認得出。
- `== publish`：先看容器裡發布是否啟用（`LOTTO_STUDIO_BUNDLE_REPO` 非空，不顯示其值）。未啟用印 `publishing=off`；啟用時須讀到 `publish_state.json` 與其修改時間（UTC；最後一次實際傳送成功或失敗的時間，沒有變動的發布不改它）。讀不到＝沒有發布成功的證明。
- `== dsm` 為可選段，不影響完整與否：`dsm=NV none`＝查詢成功但沒有名為 `LOTTO_STUDIO_monitor` 的任務；`dsm=NV error exit=<碼>`＝查詢失敗或被拒，不是「沒有任務」。兩者都改在 DSM「任務排程表」查看。`synoschedtask` 不是官方文件記載的指令。

各段依序為：電腦備份排程與兩份日誌（各最後 20 行）、NAS 監看輸出與結束碼、發布狀態與時間、DSM 監看任務的指令碼與上次執行時間、結果，最後是 `== share`（摘要、更新紀錄與每日來源紀錄中目標日的列）。遠端命令各段以本機替身指令驗過結束碼與判讀；PowerShell 5.1、`ssh`、NAS 的 shell、`sed`、`grep` 與容器內 `date -r`、`printenv` **未實測**。

兩份紀錄的挑列寫法只照程式核對（`19951fd` 的欄位相同），**未在 NAS 實測**；`for`、`stored`、`HTTP=` 三欄也沒有用真實的每日紀錄或伺服器拒絕紀錄試過。兩份紀錄只往後追加。要認 12-29 那幾次讀取，看 `target=2026-12-29` 下的 `started` 列，其下一列若不是另一筆 `started`，就是該次結果（`at` 是 UTC，`12-29T16:30` 左右＝台北 12-30 00:30）。

## 發布加密資料包到私人庫（D-063）

**現況：第一階段（NAS → 私人庫）已啟用並取回比對（2026-12-26）。Streamlit 讀取依 [D-093](../../DECISION_LOG.md)：正式 APP 建立、確認未登入開不了之後，即可在 APP 頁面貼讀取權杖與金鑰；雲端行為上線後補驗。** 放行清單 `CLOUD_TRANSFER_ALLOWED` 只含官方年度檔的兩個來源 ID（NAS 下載、Owner 匯入）；每日資料檔另用 `DAILY_TRANSFER_ALLOWED`，只含 `ctbc:result-page`；兩者不互通，其他來源一律拒絕。沒有發布設定就不會傳送，資料更新照常；要停止傳送即移除發布設定。

- **會傳**：加密後的開獎事實（彩種、期別、日期、號碼、來源 ID、取得時間、雜湊）與來源紀錄（網址、SHA-256、時間）。加密在 NAS 上完成。
- **不傳**：官方原始 ZIP、CSV、每日結果頁原始頁、完整原始文件、每日來源的執行紀錄與停止原因，以及銷售額、獎金。
- 年度觀測檔有任何一列不在清單內，該次整批不送，`status` 列 `publish_failed`。
- 每日資料檔（`daily/`）檢查不過時只略過該檔，年度檔照常送；原因代碼隨資料包傳送，APP 的「更新結果」會列出，`status` 列 `daily_skipped_…`（見「每日來源」）。

順序：建立下列五項 → `check-store` 權限檢查 → L-A07 核證 → NAS 升級到通知的版本 → `publish-on` 並發布第一份 → 電腦取回、還原並比對。

### Owner 需建立（約 10 分鐘；依 GitHub 官方文件 4810584，畫面不同時以實際為準）
開啟預填連結後核對粗體項目即可。權杖與金鑰只顯示一次，存進自己的密碼管理工具；**不要貼到對話、Issue 或任何 Repository**。

1. **私人庫**：開啟 <https://github.com/new?name=lotto-bundle&visibility=private>，確認 Visibility 是 **Private**，加入 **README**（否則沒有分支可寫），按 Create repository。建立後預設分支須為 `main`。此庫只放加密資料包 `draws.lsbundle`，不要邀請協作者。
2. **讀取權杖（給 APP）**：開啟 <https://github.com/settings/personal-access-tokens/new?name=lotto-app-read&expires_in=none&contents=read>，Repository access 選 **Only select repositories** 並只勾該庫，確認 Expiration 是 **No expiration**（D-076）、Contents 是 **Read-only**，按 Generate token。
3. **寫入權杖（給 NAS）**：開啟 <https://github.com/settings/personal-access-tokens/new?name=lotto-nas-write&expires_in=none&contents=write>，同樣只勾該庫，確認 **No expiration**、Contents 是 **Read and write**。兩把不可互換：寫入權杖不得放進 APP。
   **不要選 All repositories**：那會讓寫入權杖能改你帳號下所有庫，包含公開程式庫。建立後在權杖頁面確認只列出 1 個庫，且**權限只有 Contents 與必附的 Metadata**；`check-store` 只抽查三種管理類權限，不能取代這一眼。
4. **金鑰**：在 Windows PowerShell 執行下列指令，保存印出的一行（遺失就無法解開既有資料包，須換新金鑰重新發布）：

```
py -3.12 -c "import base64,os;print(base64.b64encode(os.urandom(32)).decode())"
```

5. **最低時間**：APP 拒絕早於此時間建立的資料包。首次設定取當下的 UTC 時間。年份必須是西元（例如 2026）；APP 會拒絕早於 2026-12 的值。更換金鑰時的時間 T 也用同一指令：

```
[DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ", [cultureinfo]::InvariantCulture)
```

### 權限檢查（傳輸前必做，L-A07 依此核證）
先依「備份」下載備份工具（須為含本功能的版本）。權杖與金鑰在隱藏輸入時貼上，不會顯示、不會留在指令紀錄：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $toolsha = '<備份工具版本>'; $toolHash = '<備份工具 SHA-256>'; $repo = '<擁有者>/<庫名>'
    $tool = "C:\ls-nas\LOTTO_STUDIO-$toolsha\deploy\nas\owner_pc.py"
    try {
        if ("$toolsha $toolHash $repo" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        if ("$(py -3.12 -V)" -notlike 'Python 3.12*') { throw '找不到 Python 3.12' }
        if (-not (Test-Path $tool)) { throw "找不到 $tool，請先下載備份工具" }
        if ((Get-FileHash $tool).Hash -ne $toolHash) { throw '備份工具雜湊不符' }
        py -3.12 -I -B $tool check-store --repo $repo
        if ($LASTEXITCODE) { throw "有項目未通過或需人工確認（結束碼 $LASTEXITCODE）" }
        'STORE-OK'
    } catch { "停止：$_" }
}
```

預期 15/15 項通過與 `STORE-OK`；任一項不是「通過」即停止。

共 15 項：該庫為私人、不是公開程式庫、沒有發布成網站、協作者只有本人；讀取權杖不能寫、寫入權杖不能寫公開程式庫；兩把都只看得到這一個私人庫等。另列兩行「期限」只供閱讀，不計入通過項數：永久權杖是 Owner 核准的政策（D-076），不是檢查通過；工具只能由 GitHub 沒有回報到期日推斷為永久，以權杖頁面顯示為準。輸出只有「通過／未通過／需人工確認」，可以直接貼回。它只以固定文字 `permission test` 試寫（不屬於任何分支或檔案），不傳開獎資料。「需人工確認」不算通過，請對照 GitHub 畫面並回報。GitHub 的實際回應未在真實服務驗證。

### APP 私人部署庫（[D-097](../../DECISION_LOG.md)；**已停用，T-146**）
部署庫收的是簽章但**未加密**的整理資料，簽章分離啟用前程式擋下：`install.py deploy-on` 一律拒絕、不詢問秘密、不改設定；舊版留下的部署庫設定也不再寫出（`publish` 照常送加密資料包，並印出「部署庫設定已忽略」）。要清除舊設定執行 `publish-off`（發布設定一併清除，之後重新 `publish-on`），並到 GitHub 刪掉部署庫權杖。本項須先升級到含 T-146 的版本才生效。設計說明見 [deploy/cloud](../cloud/README.md)。

### NAS 設定（收到 L-A04 通知後）
先依「升級」更新到通知的版本，再執行（避開 19:15～20:15）。它先實測設定檔只有 root 可讀（以 NAS 每個帳號逐一試讀，不符就停止、不詢問秘密），再存入設定並立即發布第一份：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = '<SHA>'
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $share = '/volume1/LOTTO_STUDIO'
    $send = '/usr/local/bin/docker exec lotto-studio-nas_updater_1 /deps/venv/bin/python -I -B /app/scripts/data_cli.py --data-dir /data publish --github'
    $do = "python3 -I -B install.py publish-on && $send"
    try {
        if ("$sha $me $port" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        $h1, $h2 = 'install.py', 'nas_run.py' | ForEach-Object {
            $file = "C:\ls-nas\LOTTO_STUDIO-$sha\deploy\nas\$_"
            if (-not (Test-Path $file)) { throw "找不到 $file，請先做步驟 2" }
            (Get-FileHash $file).Hash.ToLower()
        }
        ssh -t -p $port $me "cd $share/incoming/code/deploy/nas && printf '%s  %s\n' $h1 install.py $h2 nas_run.py | sha256sum -c && sudo sh -c '$do'"
        if ($LASTEXITCODE) { throw "NAS 端沒有完成，原因見上方（結束碼 $LASTEXITCODE）" }
        'PUBLISH-ON-OK'
    } catch { "停止：$_" }
}
```

預期「已實測只有 root 可讀」、「完成。」、一行含 `bytes` 的結果與 `PUBLISH-ON-OK`；雜湊或輸入格式不符即停止。已出現「發布設定已存入」而發布失敗時：貼錯庫名、權杖或金鑰就重貼本區塊，網路問題則用下面的重送區塊（連不上時最久約 6 分鐘才會停止，不是當機）。

依序輸入庫名、寫入權杖、金鑰（後兩項不顯示）。三項寫入 `config/nas.env`（只有 root 可讀），更新服務隨即以新設定重新啟動；升級與回復都會保留。NAS 管理員可由容器設定看到這些值。格式不符時不變更任何設定。

接著在電腦執行「[從資料包還原](#從資料包還原災難復原與演練)」，以讀取權杖取回並比對。

只重送、不重設時用本區塊（資料未變也要重送時，在 `--github` 後加 `--force`）：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'
    $cli = "sudo /usr/local/bin/docker exec lotto-studio-nas_updater_1 /deps/venv/bin/python -I -B /app/scripts/data_cli.py --data-dir /data"
    try {
        if ("$me $port" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        ssh -t -p $port $me "$cli publish --github"
        if ($LASTEXITCODE) { throw "發布失敗（結束碼 $LASTEXITCODE）" }
        'PUBLISH-OK'
    } catch { "停止：$_" }
}
```

預期一行含 `bytes`（或 `unchanged`）的結果與 `PUBLISH-OK`；失敗即停止。

- 更新與快照成功後自動發布；更新失敗時也發布該次結果與原有資料，供 APP 警示。兩個觀測檔、更新紀錄、金鑰與程式版本都沒變就不重送（紀錄在 `data/publish_state.json`）。
- 每次寫入前都確認該庫回報 `private=true`，否則不送；一律拒絕公開程式庫。
- 失敗（權杖、網路、庫非私人等）時，該次執行結束碼非 0，`status` 列 `publish_failed`。之後沒有應讀期別的喚醒（01:45、07:30、13:00）與隔日 00:30 會自動再送（需含此修正的版本；較舊版本只在隔日 00:30），或用上面的重送區塊。
- 回復到尚無發布功能的 `a0283d9` 時不會傳送，`status` 也不會提示；裝回新版即恢復。

### 停止傳輸
發現來源授權衝突、平台條款限制、資料外流或安全異常時（D-068 第 8 點），立即依序做並回報：

1. 在 <https://github.com/settings/personal-access-tokens> 刪除 `lotto-nas-write`：**立刻生效**，NAS 之後送不出去。懷疑外流時連 `lotto-app-read` 一起刪除，並刪除該私人庫。
2. 清除 NAS 上的發布設定（資料更新照常）：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = '<SHA>'; $do = 'publish-off'
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $share = '/volume1/LOTTO_STUDIO'
    try {
        if ("$sha $me $port" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        $h1, $h2 = 'install.py', 'nas_run.py' | ForEach-Object {
            $file = "C:\ls-nas\LOTTO_STUDIO-$sha\deploy\nas\$_"
            if (-not (Test-Path $file)) { throw "找不到 $file，請先做步驟 2" }
            (Get-FileHash $file).Hash.ToLower()
        }
        ssh -t -p $port $me "cd $share/incoming/code/deploy/nas && printf '%s  %s\n' $h1 install.py $h2 nas_run.py | sha256sum -c && sudo python3 -I -B install.py $do"
        if ($LASTEXITCODE) { throw "NAS 端沒有完成，原因見上方（結束碼 $LASTEXITCODE）" }
        'PUBLISH-OFF-OK'
    } catch { "停止：$_" }
}
```

預期「完成。」與 `PUBLISH-OFF-OK`；出現「停止：」時更新服務可能仍持有舊設定，先確認第 1 步已刪除權杖再重跑。

3. 第二階段啟用後另需（不論是否懷疑外流），依序：在 GitHub 刪除 `lotto-app-read` → 每台裝置在 APP 按「登出並清除此裝置」→ 移除下節三項 APP 設定 → Reboot app → 確認各頁不再顯示遠端資料（雲端未實測，於 T-35、T-58 驗）。**五步都要做：讀取權杖仍有效時，APP 可能一直讀取，沒有時間上限。**

會簽章的版本（資料包第 4 版）已核證、NAS 已升級到 `19951fd`；之後每次改版仍須依 D-068 第 9 點重核後才升級。

已送出的密文與 Streamlit 依條款取得的授權收不回（見 E-4）；金鑰外洩時換金鑰不能補救舊版。

### APP（Streamlit 設定與裝置設定，D-081）
**正式 APP 確認未登入開不了、基本憑證保護與平台條款符合後才填設定與貼權杖、金鑰（D-093；讀取權杖 90 天換密鑰一項 Owner 接受解釋風險，非已合規）。** 另須把 NAS 升級到會簽章的版本（資料包第 4 版）並重新發布；`aa02f2c` 產生的第 3 版沒有簽章，APP 一律拒收，備份還原仍可用。

APP 設定只有三項，都不是秘密，須是**最上層**鍵（寫在任何 `[區段]` 之前，Streamlit 才會設成環境變數）：

```toml
LOTTO_STUDIO_BUNDLE_REPO = "<擁有者>/<庫名>"
LOTTO_STUDIO_BUNDLE_MIN_TIME = "<最低時間>"
LOTTO_STUDIO_BUNDLE_VERIFY_KEY = "<NAS 發布結果的 verify_key，以 ed25519: 開頭>"
```

**權杖、金鑰、`[auth]` 都不要放進 Streamlit 設定**；偵測到就停用遠端資料。讀取權杖與金鑰改在 APP 頁面貼一次，只存在該裝置的瀏覽器；每台裝置各做一次，清除網站資料後須重貼。權杖與金鑰留在該裝置的瀏覽器檔案內、未另加密：只在自己的裝置使用，裝置遺失或轉讓時照「懷疑洩漏」處理。只能貼 `lotto-app-read`（權限頁為 Contents: Read-only），不能貼 NAS 的 `lotto-nas-write`；`check-store` 的「讀取權杖不能寫入」可核對。APP 須為私人、檢視者只有 Owner。

頁面開啟時約每 10 分鐘重新確認一次，NAS 新發布、修正或撤銷權杖最遲約 10 分鐘後生效（按「重新讀取」立即生效）；連不上 GitHub 時最多沿用 24 小時。

### 零列資料包：只驗連線與安全（D-087 第 1 項、D-089）

**這不是產品驗收。** 資料包只有表頭、不含任何開獎紀錄，只驗格式、登入隔離、連線、加密、撤銷、竄改、過期及防回放；資料解析、顯示與計算仍要真實資料另行驗收。D-093 起這不再是啟用前置（選用）。執行時：上節「不要填設定」指正式庫、正式權杖與金鑰，本節只用**另一個測試私人庫**。**不得上傳到正式私人庫**，不得覆寫 NAS 的資料包；不建立預覽版。

庫名用在 GitHub 實際建立的測試庫，權杖用 GitHub 實際簽發的，金鑰由本工具產生（與本章「Owner 需建立」第 4 項同一產生器）；三者都不得手造。包內時間一律是產生當下的電腦時間（先確認電腦時間正確），不得改寫。

在自己的電腦執行（先照根目錄 [README](../../README.md) 安裝相依套件）。`<SHA>` 是所用程式版本的完整 commit SHA；輸出目錄要不存在或是空的，且不在任何 git 儲存庫內：

```
py -3.12 scripts/empty_bundle.py --out C:\ls-empty-test --code-ref <SHA>
```

程式沒有網路功能，不讀正式金鑰與任何資料目錄。測試金鑰與「另一把金鑰」只寫在本機的 `test-keys.txt`（不顯示在畫面），`app-settings.toml` 是 APP 的三項設定（非秘密）。`1-earlier`、`2-latest` 在實際相隔的兩個時刻各產一包；`3-tampered`（密文）、`4-bad-signature`（簽章）、`5-wrong-version`（版本位元組）是改動 `2-latest` 的位元組。

**準備**：建立測試私人庫（Private、有 README、分支 `main`）；簽發只看得到它、Contents 為 Read-only 的讀取權杖；每台裝置先按「登出並清除此裝置」；APP 設定改成 `app-settings.toml`（填入測試庫名；原值先記下），Reboot app。上傳方式：GitHub 網頁 Add file → Upload files，把指定資料夾內的 `draws.lsbundle` 傳到庫的根目錄（同名覆蓋）。

依序做。「元件」是頁面上方「私人資料」那一塊，「頁面」是策略選號頁的「遠端資料未載入：…」。換檔後開「管理」按「重新讀取」；仍是上一個檔的結果時，稍候再按一次。下列訊息依程式碼核對，**尚未實測**。

| # | 檢查 | 作法 | 預期訊息 |
|---|---|---|---|
| 1 | 登入隔離 | 傳 `2-latest`；未受邀帳號或未登入瀏覽器開網址；另一台未設定的裝置開 APP | 前者由平台擋下；後者元件「此裝置尚未設定。」、頁面「此裝置尚未設定唯讀權杖與金鑰。」 |
| 2 | 加密（金鑰不符） | 貼讀取權杖與「另一把金鑰」後保存 | 「未保存：解密失敗：金鑰錯誤或內容遭改動。…」 |
| 3 | 格式、連線 | 貼讀取權杖與「測試金鑰」後保存 | 元件「已載入。」；頁面與資料健康頁「資料檔沒有任何期別。」 |
| 4 | 竄改簽章（伺服器驗章） | 傳 `4-bad-signature` | 元件「伺服器已拒絕這份資料包。」；頁面「資料包簽章不符，拒絕載入。」 |
| 5 | 竄改密文 | 傳 `3-tampered` | 元件「解不開資料包。」；頁面「解密失敗：金鑰錯誤或內容遭改動。」 |
| 6 | 格式版本 | 傳 `5-wrong-version` | 元件「資料包版本不符。」；頁面「資料包不是目前支援的版本。」 |
| 7 | 防回放（裝置） | 先傳回 `2-latest` 確認「已載入。」，再傳 `1-earlier` | 元件「已擋下較舊的資料包。」；頁面「資料包早於此裝置已接受的版本，拒絕載入。」 |
| 8 | 防回放（伺服器） | 仍是 `1-earlier`，APP 不重啟；按「登出並清除此裝置」後重貼權杖與測試金鑰 | 元件「伺服器已拒絕這份資料包。」；頁面「資料包早於固定最低時間或本次執行已接受的版本，拒絕載入。」 |
| 9 | 過期（早於最低時間） | 傳回 `2-latest`；用「Owner 需建立」第 5 項指令取此刻時間，設為 `LOTTO_STUDIO_BUNDLE_MIN_TIME`，Reboot app；按「登出並清除此裝置」後重貼權杖與測試金鑰 | 同第 8 項（此時只剩最低時間能擋） |
| 10 | 撤銷 | 最低時間改回 `app-settings.toml` 的值，Reboot app，重新整理頁面確認「已載入。」；在 GitHub 刪除讀取權杖後按「重新讀取」 | 元件「權杖無效。」；頁面「GitHub 不接受讀取權杖（錯誤、過期或已撤銷）。」 |

**未實測：時間超前。** 拒收超前 5 分鐘以上的資料包，不編造時間就做不出實測包；只做靜態核對：`data/bundle.py` 的 `_parse` 在 `created > latest`（目前時間加 5 分鐘）時拒收，APP 顯示「資料包建立時間超前目前時間，拒絕載入。」。APP 重啟後伺服器擋舊資料包只靠最低時間（見下節「回放風險」）。

**收尾（必做）**：每台裝置按「登出並清除此裝置」→ APP 設定改回原值（原本沒有就移除三項）→ Reboot app → 刪除測試權杖與測試庫 → 刪除本機輸出目錄。不做登出與重啟時，裝置與 APP 會記得測試包的時間，可能拒收較早產生的正式資料包。

### 從資料包還原（災難復原與演練）
需要電腦上已有同一版程式碼（「升級」或安裝步驟 2 會下載），不需另外下載備份工具。首次執行先在 `C:\ls-nas\restore-venv` 安裝固定雜湊的套件，再依序詢問寫入權杖、讀取權杖、金鑰（權限檢查 15 項全過才取回，並確認私人庫除 `README.md` 外只有資料包）、再一次金鑰（解開用）、NAS 的登入與 `sudo` 密碼（比對用）；都不顯示，金鑰用完即從環境變數清除。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = '<SHA>'; $digest = '<摘要>'; $repo = '<擁有者>/<庫名>'; $code = "C:\ls-nas\LOTTO_STUDIO-$sha"
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $share = '/volume1/LOTTO_STUDIO'
    $saved = ''
    $venv = 'C:\ls-nas\restore-venv'; $python = "$venv\Scripts\python.exe"
    $at = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmss', [cultureinfo]::InvariantCulture)
    $bundle = "C:\ls-nas\draws-$at.lsbundle"; $to = "C:\ls-nas\restored-$at"
    try {
        $need = @($sha, $digest); if (-not $saved) { $need += $repo }; if ($me) { $need += $me, $port }
        if ("$need" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        if ($saved -and -not (Test-Path $saved -PathType Leaf)) { throw "找不到 $saved" }
        if ("$(py -3.12 -V)" -notlike 'Python 3.12*') { throw '找不到 Python 3.12' }
        if (-not (Test-Path $code)) { throw "找不到 $code，請先做「升級」或步驟 2" }
        if ("$(py -3.12 -I -B $code\deploy\nas\nas_run.py --print-digest)" -ne $digest) { throw '程式碼摘要不符' }
        if ("$(Get-Content $venv\ready -ErrorAction SilentlyContinue)" -ne $digest) {
            py -3.12 -m venv --clear $venv
            if ($LASTEXITCODE) { throw "建立 Python 環境失敗（結束碼 $LASTEXITCODE）" }
            py -3.12 -I -B $code\deploy\nas\nas_run.py --data-requirements | Set-Content $venv\need.txt -Encoding ascii
            if ($LASTEXITCODE) { throw "取得套件清單失敗（結束碼 $LASTEXITCODE）" }
            & $python -m pip install --quiet --disable-pip-version-check --only-binary=:all: --require-hashes -r $venv\need.txt
            if ($LASTEXITCODE) { throw "套件安裝失敗（結束碼 $LASTEXITCODE）" }
            Set-Content $venv\ready $digest
        }
        if ($saved) { $bundle = $saved } else {
            py -3.12 -I -B $code\deploy\nas\owner_pc.py check-store --repo $repo --save $bundle
            if ($LASTEXITCODE) { throw "檢查未通過或取回失敗（結束碼 $LASTEXITCODE）" }
        }
        $secret = Read-Host '貼上金鑰以解開資料包（貼上後按 Enter，不會顯示內容）' -AsSecureString
        $env:LOTTO_BUNDLE_KEY = [Net.NetworkCredential]::new('', $secret).Password
        & $python -I -B $code\scripts\data_cli.py unpack --bundle $bundle --to $to
        if ($LASTEXITCODE) { throw "還原失敗（結束碼 $LASTEXITCODE）" }
        $l, $p = 'L', 'P' | ForEach-Object { (Get-FileHash "$to\observations\draws_$_.csv" -ErrorAction Stop).Hash.ToLower() }
        "大樂透 $l"; "威力彩 $p"
        if ($me) {
            ssh -t -p $port $me "cd $share/data/observations && printf '%s  %s\n' $l draws_L.csv $p draws_P.csv | sudo sha256sum -c"
            if ($LASTEXITCODE) { throw "無法確認與 NAS 相同，原因見上方（結束碼 $LASTEXITCODE）" }
            '與 NAS 逐位元組相同'
        }
        'UNPACK-OK'
    } catch { "停止：$_" } finally { Remove-Item Env:LOTTO_BUNDLE_KEY -ErrorAction SilentlyContinue }
}
```

預期 15/15 項通過、「已用讀取權杖取回加密資料包」、「與 NAS 逐位元組相同」與 `UNPACK-OK`；摘要、套件雜湊、權限、金鑰、內容或 NAS 比對任一不符即停止，可直接重貼。兩個觀測檔的 SHA-256 由 NAS 自動比對（與 `cli status` 的 `observations_sha256` 同一算法、同一檔案），相同即期數與內容都相同，不必自行核對；不符且期間 NAS 有更新時，重送後再貼一次。NAS 已毀而只要還原時，把 `$me` 改成 `''` 即不比對（`$port` 可不填）。權杖已撤銷或只剩先前取回的檔案時，把 `$saved` 改成該檔路徑（例如 `'C:\ls-nas\draws-….lsbundle'`）：不連 GitHub、不問權杖，`$repo` 可不填；這只證明該檔可還原，不算取回驗收，且檔案較舊時與 NAS 比對不符是正常的。輸出不含號碼，可直接回傳。每次還原到新的 `restored-…` 資料夾，內為**未加密**的觀測檔，核對後可自行刪除。還原兩個觀測檔；第 4 版資料包若含每日資料檔，另還原到 `daily\`（不與 NAS 比對）。不含原始年度檔。

### 撤銷與更換（沒有定期輪替，D-076）
權杖為永久，平時不需維護。**發現洩漏、異常存取或權限變更時必須立即更換**：懷疑洩漏先照「停止傳輸」刪除權杖，再做：

1. 建立兩把新權杖與新金鑰，重跑「權限檢查」與 `publish-on`。
2. 記下目前 UTC 時間 T，執行 `cli publish --github --force`。
3. APP 設定換成新的 `verify_key`，並把**最低時間提高到 T**，重啟 APP；每台裝置按「登出並清除此裝置」後貼上新的讀取權杖與金鑰。
4. 刪除舊權杖。

簽章不另存私鑰，由金鑰推算：金鑰遺失或洩漏時照上列步驟換新，舊公鑰即失效；取得金鑰的人也能產生有效簽章，所以金鑰洩漏時不能只換權杖。

- **永久不等於不會失效**：GitHub 會自動撤銷一年未使用、或被推送到公開庫的權杖（[官方文件](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/token-expiration-and-revocation)）。失效時 NAS 的 `status` 列 `publish_failed`，APP 停止顯示資料。
- **程式不會主動偵測異常存取**：請留意 GitHub 的安全通知信；`check-store` 可隨時重跑，確認權限沒有變動。
- **回放風險**：APP 閒置 12 小時即休眠，重啟後伺服器擋舊資料包的只有最低時間；裝置另記得自己接受過的最新版本，清除後即失效。取消輪替後最低時間不再定期提高，兩者都不在時，能寫入私人庫的人可放回較舊的資料包；頁面仍會標示資料過期與同步過期。可隨時只做第 2、3 步提高它，非必要。
- **平台條款（未解決）**：[Streamlit 條款](https://streamlit.io/terms-of-use)（November 2025）Community Cloud 附錄要求提供給它的密鑰至少每 90 天更換，不適用只在 NAS 的寫入權杖。APP 端改為權杖與金鑰只存瀏覽器、不送伺服器（D-081），但這是否等於「未提供給平台」是條款解釋，未獲證明；第二階段須經實測、獨立稽核與最終啟用裁定。

資料庫的 git 歷史保留每一版舊密文：金鑰外洩時舊版同樣可被解開，換金鑰不能補救，須刪除該庫後重建。

## 併發鎖
寫入資料的指令互斥（`data/.lock`）。鎖由核心持有，程序結束、被終止或重開機即自動釋放，殘留的鎖檔不需刪除。等待超過 `--lock-timeout`（預設 600 秒）即失敗並顯示持有者。只適用本機磁碟區，不要把 `data` 放在 SMB／NFS。

## 備份
快照用硬連結節省空間，**不是備份**。備份指令以 SSH 取回最新快照到 Windows 電腦，逐檔驗證並實際演練還原，**全部通過才存入** `$to\<時間戳>`，結果記在 `$to\backup_log.jsonl`。`$to` 是電腦上的資料夾（路徑不要有空格），下列各區塊須一致；`<備份工具版本>` 與雜湊由 L-A04 提供，它與 NAS 上執行的部署版本不同，不要沿用 `<SHA>`。先下載備份工具：

**手填與停讀檔（T-202）**：含此修正的版本，快照另以複製（非硬連結）收入 `schedule_exceptions.json`（手填的開獎日變更）與 `daily_stop.json`（停讀每日頁），兩者有增、改、刪就另建新快照；還原後停讀與手填日期照舊。舊快照照常驗證與還原。`f7217f9` 與更早版本（含 NAS 現行的 `19951fd`）的快照**不含**這兩個檔：用這種快照還原後，先手動重建（見「[延期、停開、臨時加開](#延期停開臨時加開)」；原本停讀的重新 `touch daily_stop.json`），再啟動更新。

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $toolsha = '<備份工具版本>'; $toolHash = '<備份工具 SHA-256>'
    $tool = "C:\ls-nas\LOTTO_STUDIO-$toolsha\deploy\nas\owner_pc.py"
    try {
        if ("$toolsha $toolHash" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        Invoke-WebRequest "https://github.com/Wen-2027/LOTTO_STUDIO/archive/$toolsha.zip" -OutFile "$env:TEMP\ls-tool.zip" -UseBasicParsing
        Expand-Archive "$env:TEMP\ls-tool.zip" C:\ls-nas -Force -ErrorAction Stop
        if ((Get-FileHash $tool).Hash -ne $toolHash) { throw '備份工具雜湊不符' }
        'TOOL-OK'
    } catch { "停止：$_" }
}
```

預期 `TOOL-OK`；下載失敗或雜湊不符即停止。

**手動**（輸入一次 NAS 密碼；自動方式不能用時的備援）：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $to = 'C:\LOTTO_BACKUP'
    $toolsha = '<備份工具版本>'; $toolHash = '<備份工具 SHA-256>'
    $tool = "C:\ls-nas\LOTTO_STUDIO-$toolsha\deploy\nas\owner_pc.py"
    try {
        if ("$me $port $toolsha $toolHash" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        if ("$(py -3.12 -V)" -notlike 'Python 3.12*') { throw '找不到 Python 3.12' }
        if (-not (Test-Path $tool)) { throw "找不到 $tool，請先下載備份工具" }
        if ((Get-FileHash $tool).Hash -ne $toolHash) { throw '備份工具雜湊不符' }
        py -3.12 -I -B $tool backup --ssh $me --port $port --to $to
        if ($LASTEXITCODE) { throw "備份沒有完成（結束碼 $LASTEXITCODE）" }
        'BACKUP-OK'
    } catch { "停止：$_" }
}
```

預期「逐檔雜湊與還原演練通過」與 `BACKUP-OK`；連線或任一檢查失敗即停止，不存入。

**自動，每週三、六 12:00**（手動成功一次後才設定；電腦須開機且已登入，錯過則之後補跑一次）。先建立備份專用金鑰：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $key = "$env:USERPROFILE\.ssh\lotto_backup"
    $toolsha = '<備份工具版本>'; $toolHash = '<備份工具 SHA-256>'
    $tool = "C:\ls-nas\LOTTO_STUDIO-$toolsha\deploy\nas\owner_pc.py"
    try {
        if ("$me $port $toolsha $toolHash" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        if ("$(py -3.12 -V)" -notlike 'Python 3.12*') { throw '找不到 Python 3.12' }
        if (-not (Test-Path $tool)) { throw "找不到 $tool，請先下載備份工具" }
        if ((Get-FileHash $tool).Hash -ne $toolHash) { throw '備份工具雜湊不符' }
        py -3.12 -I -B $tool backup-key --ssh $me --port $port --key $key
        if ($LASTEXITCODE) { throw "金鑰沒有登記成功（結束碼 $LASTEXITCODE）" }
        'KEY-OK'
    } catch { "停止：$_" }
}
```

預期「[2/2]」與 `KEY-OK`；登記失敗或金鑰未受限即停止。已登記過的金鑰不必重做。

接著下載並核對排程腳本 [`backup_task.ps1`](backup_task.ps1)、登記排程並立即試跑（重跑會覆寫同名排程，不會多出一份）；腳本版本與雜湊由 L-A04 提供：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $nas = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'
    $to = 'C:\LOTTO_BACKUP'; $key = "$env:USERPROFILE\.ssh\lotto_backup"; $job = "$to\backup_task.ps1"
    $tool = 'C:\ls-nas\LOTTO_STUDIO-<備份工具版本>\deploy\nas\owner_pc.py'
    $from = 'https://raw.githubusercontent.com/Wen-2027/LOTTO_STUDIO/<排程腳本版本>/deploy/nas/backup_task.ps1'
    $toolHash = '<備份工具 SHA-256>'
    $jobHash = '<腳本 SHA-256>'
    try {
        if ("$nas $port $tool $from $toolHash $jobHash" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        if ((Get-TimeZone).Id -ne 'Taipei Standard Time') { throw '電腦時區不是台北' }
        if ("$(py -3.12 -V)" -notlike 'Python 3.12*') { throw '找不到 Python 3.12' }
        foreach ($p in $to, $key, $tool) { if (-not (Test-Path $p)) { throw "找不到 $p" } }
        if ((Get-FileHash $tool).Hash -ne $toolHash) { throw '備份工具雜湊不符' }
        Invoke-WebRequest $from -OutFile "$job.new" -UseBasicParsing
        if ((Get-FileHash "$job.new").Hash -ne $jobHash) { throw '排程腳本雜湊不符' }
        Move-Item "$job.new" $job -Force
        $arg = "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy RemoteSigned -File ""$job"" -Tool ""$tool"" -Nas $nas -Port $port -To ""$to"" -Key ""$key"""
        $act = New-ScheduledTaskAction -Execute powershell.exe -Argument $arg
        $when = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Wednesday,Saturday -At 12:00
        $set = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 3)
        Register-ScheduledTask -TaskName LOTTO_STUDIO_backup -Action $act -Trigger $when -Settings $set -Force -ErrorAction Stop | Out-Null
        Start-ScheduledTask -TaskName LOTTO_STUDIO_backup -ErrorAction Stop
        "2B-OK 已登記並開始試跑 $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
    } catch { "停止：$_" }
}
```

預期 `2B-OK`；時區、檔案、雜湊不符或登記失敗即停止。

確認結果（等排程跑完才印出；`backup_log.jsonl` 是 UTC 時間）：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $to = 'C:\LOTTO_BACKUP'; $name = 'LOTTO_STUDIO_backup'
    try {
        while ("$((Get-ScheduledTask $name -ErrorAction Stop).State)" -in 'Running', 'Queued') { Start-Sleep 2 }
        $info = Get-ScheduledTaskInfo $name -ErrorAction Stop
        $log = "$(Get-Content "$to\backup_task.log" -Encoding UTF8 -Tail 1)"
        $row = Get-Content "$to\backup_log.jsonl" -Encoding UTF8 -Tail 1 | ConvertFrom-Json
        $log; "備份紀錄：ok=$($row.ok) at=$($row.at)"
        $info | Format-List LastRunTime, LastTaskResult, NextRunTime
        $since = $info.LastRunTime.AddSeconds(-2)
        if ($info.LastTaskResult -ne 0) { throw "結束碼 $($info.LastTaskResult)" }
        if ($log -notmatch '^(\S+ \S+) exit 0 ' -or [datetime]::Parse($Matches[1]) -lt $since) { throw 'backup_task.log 沒有本次的成功紀錄' }
        if (-not $row.ok -or ([datetime]$row.at).ToLocalTime() -lt $since) { throw 'backup_log.jsonl 沒有本次的成功紀錄' }
        '2C-OK 試跑成功'
    } catch { "停止：$_" }
}
```

預期 `2C-OK`；結束碼不為 0，或兩份紀錄沒有本次的成功紀錄即停止。

- **排程的行為**：不詢問、不停在視窗、不重試，失敗就等下一次排程；執行中不會再開第二份，最長 3 小時。時段依電腦本地時間判斷，電腦時區須是台北；18:45～20:15 之間啟動（多為錯過後補跑）時，等到 20:15 才連 NAS；提早到 18:45 是因為一次取回最長 30 分鐘。
- **失敗時沒有通知**：結束碼在工作排程器的「上次執行結果」，原因在 `backup_task.log` 與 `backup_log.jsonl`。請偶爾看最後一筆成功的時間。
- **金鑰的權限**：它在 NAS 上被限定為只能執行「送出最新快照」這一個指令，不能開指令列、改檔、轉送連線或讀其他資料夾；登記時會實測，沒有受限就拒絕使用。不修改 DSM 設定，也不更改家目錄權限：帳號沒有家目錄或 NAS 不接受金鑰時，程式停止並改用手動。撤銷：刪除 NAS 上 `~/.ssh/authorized_keys` 中以 `lotto-backup` 結尾的各行。
- **失敗與重跑**：未通過檢查的內容一律自動清除，直接重跑即可。執行中斷電或強制關閉時可能留下 `unchecked-…`，不影響重跑，可自行刪除。已存入的備份不刪除、不覆寫；發現既有備份損壞時，先取得並驗證新副本，再把損壞的移到 `damaged-…` 保留。NAS 的同名快照與完好的既有備份內容不同時，保留既有備份並停止；既有備份一時讀不到（防毒或同步軟體占用）時也停止，不移動；若每次都讀不到（壞軌、權限被改），把該時間戳資料夾改名後重跑，即另存一份新的。
- **這不是完整的 3-2-1**：NAS 與 Windows 是兩台設備各一份，通常在同一地點，沒有異地副本；火災、竊盜或同時中勒索軟體時可能一起失去。原始年度檔可由官方來源重新取得（不保證持續提供）。
- NAS 全毀時：`py -3.12 -I -B <程式目錄>\scripts\data_cli.py --data-dir <暫存目錄> restore --snapshot <備份> --to <新目錄>`（需要驗收時的 `.venv`），再以該新目錄作為步驟 2 的 `$data` 重做安裝。
- 舊快照與舊備份都不自動刪除，容量需自行監看。

## 相容性與未驗
下列標「虛構資料」及「同上環境」的項目是 [D-086](../../DECISION_LOG.md) 之前的工程紀錄，不是任何驗收；D-086 起不再以虛構開獎資料實測。實機與真實資料驗收另計。

- **已實測**（虛構資料，x86_64 主機）：Docker 20.10.3＋Compose 1.28.5 完成安裝、套件下載失敗後重跑、升級、升級失敗與回復，其他容器與資料夾外的檔案未變；該版 Docker 的預設 seccomp 使 `python:3.12-slim`（Debian 12、13）無法開執行緒，故改用 musl 版映像；套件在模擬的無 AVX Atom（Denverton）CPU 與只有 Linux 4.4 系統呼叫的環境可用；更新、快照、還原、加密的記憶體峰值約 100 MB（年度檔接近 20 MB 上限時約 190 MB）。
- **已實測**（虛構資料）：安裝步驟 1～6 改寫為可單獨貼上之前的指令以 PowerShell 7.4 經 SSH／SCP（非 root 帳號＋`sudo`）照原文執行，含雜湊不符、重送、NAS 端安裝程式被改、資料夾不可寫、舊版 `scp`；僅改路徑與連線參數。備份與專用金鑰經真實 OpenSSH 伺服器實跑；另驗由備份還原後重新交付（模擬 NAS 全毀）。**以上都不取代實機驗收。**
- **已實測**（虛構資料，Docker 20.10.3＋Compose 1.28.5，`sudo` 的 PATH 找不到 `docker`）：由 `a0283d9` 以「升級」區塊升級、回復、再升級，`publish-on` 並發布到本機替身服務，取回、還原並與 NAS 比對，`publish-off`；PowerShell 7 經真實 SSH／SCP 照原文執行。GitHub 為替身，Windows PowerShell 5.1 與 NAS 實機未驗。
- **已實測**（同上環境）：「一鍵執行」由前一版升級、演練、啟用發布、取回比對、重貼略過，以及 `sudo` 密碼錯、驗證失敗自動回復、回復也失敗、升級中斷線。映像下載、GitHub、瀏覽器、剪貼簿與電腦排程為替身；**Windows PowerShell 5.1、DSM 的 `sudo -S` 與 NAS 實機未驗**。
- **NAS 實機已通過**（Owner 2026-12-25 回報，`a0283d9`）：Windows PowerShell 5.1 與內建 `ssh`／`scp`、DSM 的 SCP 與 GNU tar 1.32、寫入權限、核心 4.4.180+、Python 3.8.12、Docker 20.10.3、Compose 1.28.5；安裝 10／10，含 Docker Hub 與 PyPI 連線、套件可用、快照與還原演練、無連接埠、其他容器未變；`data.gov.tw` 可連；手動備份與還原演練、專用金鑰登入（備份工具 `f4dc9dc`）。國庫署年度索引當時逾時（30 秒），後續版本放寬為 90 秒，**實機未驗**。
- **未驗**：DSM 上設定檔的實際讀取權限（`publish-on` 會自行實測）；改寫為可單獨貼上的 PowerShell 區塊只以 PowerShell 7 與替身指令測過，Windows PowerShell 5.1 與實機未驗；DSM 對共用資料夾 ACL 與 `chmod` 的處理（程式逐檔設定權限；不成立時會在「安裝並測試套件」或「還原驗收資料」停下）；以自己的帳號能否讀到 `data/releases`；硬連結；國庫署主機與年度檔主機的實機連線；年度檔實際更新頻率；DSM 任務排程表的通知。
- 映像以 digest 固定，不會自動取得安全更新；升級時由 L-A04 更換 digest。
