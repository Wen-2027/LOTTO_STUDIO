# 免憑證部署（D-094、D-097）

**狀態：未啟用。** 資料存放已獲有條件批准（[DECISION_LOG](../../DECISION_LOG.md) D-097）；L-A07 核證通過、且 NAS 升級到核證版本後，才做下列一次性設定。

APP 不持有任何權杖或金鑰，使用者只需登入。**GitHub 上不存放任何解密金鑰或簽章秘密**：簽章私鑰由資料包金鑰推導，兩者都只在 NAS。

## 資料流
NAS（官方來源 → 驗證 → 整理）
- → Owner 私人庫 `draws.lsbundle`（加密，不變）
- → 隔離帳號私人部署庫 `private_data/draws.signed`（公鑰＋簽章後的整理資料，不加密；不含原始下載檔）→ Streamlit 自動更新

部署庫的 APP 程式由該庫的 [`sync-app.yml`](sync-app.yml) 每日自本公開庫抄入，不需任何密鑰。

## 為何部署庫必須放可讀資料
APP 沒有秘密時只能讀部署庫、公開網路與使用者輸入；使用者輸入已排除，公開網路只能放公開資料或沒有金鑰打不開的密文。所以資料要以可讀形式在部署庫，否則就得在 Streamlit 放密鑰（條款要求至少每 90 天更換）。

## 隔離帳號
GitHub 條款允許每人一個免費 machine account，「used exclusively for performing automated tasks」（`github/site-policy` `b9578b5`）。此帳號只放部署庫。組織不能隔離：`repo` 授權跟著授權者的帳號走。

## 一次性設定（核證通過後，集中做一次）
1. 建立隔離帳號（另一個 email、兩步驟驗證），其下建立**私人**部署庫，加入 `.github/workflows/sync-app.yml`，執行一次（庫內需先有提交，NAS 才寫得進去）。
2. 以隔離帳號建立 fine-grained 權杖：只選這一個庫、Contents 讀寫、不到期。
3. NAS 升級到通知的版本後，在電腦的 PowerShell 執行下列區塊（會問 NAS 登入與 `sudo` 密碼，再貼庫名與權杖；避開 19:15～20:15）：

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $sha = '<SHA>'
    $me = '<帳號>@<NAS 位址>'; $port = '<SSH 埠>'; $share = '/volume1/<共用資料夾>'
    $send = '/usr/local/bin/docker exec lotto-studio-nas_updater_1 /deps/venv/bin/python -I -B /app/scripts/data_cli.py --data-dir /data publish --github --force | grep deployed'
    $do = "python3 -I -B install.py deploy-on && $send"
    try {
        if ("$sha $me $port $share" -match '<') { throw '尚有 <…> 沒有換成實際值' }
        $h1, $h2 = 'install.py', 'nas_run.py' | ForEach-Object {
            (Get-FileHash "C:\ls-nas\LOTTO_STUDIO-$sha\deploy\nas\$_").Hash.ToLower()
        }
        ssh -t -p $port $me "cd $share/incoming/code/deploy/nas && printf '%s  %s\n' $h1 install.py $h2 nas_run.py | sha256sum -c && sudo sh -c '$do'"
        if ($LASTEXITCODE) { throw "NAS 端沒有完成，原因見上方（結束碼 $LASTEXITCODE）" }
        'DEPLOY-ON-OK'
    } catch { "停止：$_" }
}
```
4. 以隔離帳號建立**新的** Streamlit 帳號（不更動原帳號的連線與其他 APP），部署該庫 `main`、`streamlit_app.py`、Python 3.12，Secrets 留空，Share 只加 Owner 的 email。用未登入視窗確認打不開。
5. 新 APP 確認可用後刪除舊的 LOTTO APP；各裝置「登出並清除此裝置」，刪除 `lotto-app-read` 權杖。

## 邊界
- **APP 與部署庫必須維持私人**。保護只剩私人庫設定與 Streamlit 檢視者名單：權杖撤銷、12 小時失效、登出清除不再適用。NAS 寫入前確認部署庫自稱私人。
- APP 端驗簽只防損壞（公鑰與資料同檔）；誰能寫部署庫決定來源。NAS 的部署庫權杖可改該庫的程式（改不了 workflow），下次同步會鏡像回公開版本（塞入的檔案一併刪除）。
- NAS 到部署庫這一路**不另加密**：傳的是簽章明文，只靠 HTTPS（TLS）。
- NAS 若退回 `befb076`，舊版不使用部署設定、`publish-off` 也不會清它：到 GitHub 刪掉部署庫權杖。
- Streamlit 的 `repo` 授權只涵蓋隔離帳號（[官方說明](https://docs.streamlit.io/deploy/streamlit-community-cloud/status)）。
- 部署庫累積歷史；停用或權利人主張時：`publish-off`（或刪權杖）、刪整個部署庫與該 APP。
- 首次啟用要看到**第二次**自動更新成功，才算「NAS 更新後自動同步」。啟用時 SPEC 8.5 要同步。
- 未實測：有資料列的部署檔寫入、`deploy-on`、workflow、Streamlit 私有庫部署與自動更新。Streamlit 對同一人持有第二個帳號的規定未核實。
