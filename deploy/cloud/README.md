# 免憑證部署（D-094、D-097、D-101）

**狀態：未啟用。** 訪客只需登入，不輸入權杖或金鑰。**GitHub 上不存放資料包金鑰或簽章秘密**，APP 也不持有它們。

## 方案 A：沿用現有帳號（不採：須每 90 天人工換權杖，D-101）
NAS（`a2e71a7` 起，不必再升級）把「公鑰＋簽章後的整理資料」寫入 Owner 帳號下**第二個私人庫**的 `private_data/draws.signed`；現有私人 APP（部署自公開庫 `main`）用**只能讀那一個庫**的權杖取回、驗簽、顯示，只在該連線記憶體留 10 分鐘。

- 部署授權與資料讀取分開：Streamlit 只連公開庫時用預設授權，不需要能讀私人庫的 `repo` 權限（[官方說明](https://docs.streamlit.io/deploy/streamlit-community-cloud/status)）；讀資料靠 Secrets 裡的專庫唯讀權杖。
- **代價**：Streamlit 條款要求交給平台的密鑰至少每 90 天更換。APP 權杖到期日設 90 天，到期前在 GitHub 按 Regenerate、把新值貼進 Secrets（約幾分鐘）。沒換就讀不到資料，畫面會顯示原因；不會顯示舊資料。平台沒有自動更換的介面。
- 資料在該私人庫是**可讀**的（不含原始下載檔）；NAS 到它只靠 TLS、不另加密。D-097 原批准的存放位置是隔離帳號，改放主帳號須 Owner 同意。
- 不需要 GitHub Actions 或其 Secrets。

### 步驟
1. 建立**私人**庫（例如 `lotto-app-data`），勾選「Add a README file」。
2. 建兩個 fine-grained 權杖，都只選這一個庫：**NAS 寫入**（Contents 讀寫、不到期；只存 NAS）與 **APP 唯讀**（Contents 唯讀、90 天）。
3. NAS 啟用寫入：執行下方 PowerShell 區塊，庫名填步驟 1、權杖貼 NAS 寫入那個。
4. 現有 APP → Settings → Secrets（值不要貼到任何其他地方），存檔：
```toml
LOTTO_STUDIO_APP_REPO = "帳號/lotto-app-data"
LOTTO_STUDIO_APP_TOKEN = "APP 唯讀權杖"
```
5. 確認 Share 仍只有 Owner，未登入視窗打不開。GitHub「Settings → Applications → Authorized OAuth Apps → Streamlit」若顯示可完整控制私人庫（本方案不需要，且 L-A00 不接受廣泛授權）：先查 Streamlit 上有沒有部署自私人庫的其他 APP（含其他專案）。**有就不要撤銷，只回報**；沒有才在該頁按 Revoke、回 Streamlit 重新連接（能否只授予公開庫未核實），確認 APP 正常並回報。
6. 資料正常後刪除不再使用的 `lotto-app-read` 權杖。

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

## 方案 C：隔離帳號（零密鑰、免定期維護；2026-12-26 起 L-A04 建議）
NAS 同樣寫入私人部署庫，但該庫屬另一個只放部署庫的帳號，APP 就部署自它，資料隨部署提供，Secrets 留空。程式碼由庫內的 [`sync-app.yml`](sync-app.yml) 每日自本公開庫鏡像。

1. 建立隔離帳號（已有另一個免費 machine account 者不得再開；另一個 email、兩步驟驗證；GitHub 服務條款 B.3〔2026-04-27 版〕：每人另可有一個免費 machine account，且該帳號「used exclusively for performing automated tasks」。本方案日常只有自動化寫入、鏡像與部署，檢視 APP 用您自己的身分；但以它登入做一次性設定是否符合，條款未明說，屬解讀、非法律意見），其下建私人部署庫，加入 `.github/workflows/sync-app.yml` 執行一次。
2. 以該帳號建 fine-grained 權杖（只選此庫、Contents 讀寫、不到期），用上方方案 A 步驟後的同一個區塊啟用 NAS 寫入。
3. 以該帳號建新的 Streamlit 帳號，部署該庫 `main`、`streamlit_app.py`、Python 3.12，Secrets 留空，Share 只加 Owner。授權時瀏覽器只能登入隔離帳號。

組織不能代替隔離帳號：`repo` 授權跟著授權者走。Streamlit 對同一人持有第二個帳號的規定未核實。

## 邊界
- **APP 與寫入目的庫必須維持私人**。看得到資料的人由 Streamlit 檢視者名單決定。撤銷 APP 唯讀權杖（方案 A）最遲 10 分鐘後讀不到。NAS 寫入前確認目的庫自稱私人。
- APP 端驗簽只防損壞（公鑰與資料同檔）；誰能寫該庫決定來源。方案 C 的 NAS 權杖可改部署庫的程式（改不了 workflow），下次同步會鏡像回公開版本。方案 A 的程式來自公開庫 `main`，能併入者即能讀到 Secrets 內的唯讀權杖。
- NAS 到部署庫這一路**不另加密**：傳的是簽章明文，只靠 HTTPS（TLS）。
- NAS 若退回 `befb076`，舊版不使用部署設定、`publish-off` 也不會清它：到 GitHub 刪掉部署庫權杖。
- 目的庫累積歷史；停用或權利人主張時：`publish-off`（或刪權杖）、刪整個目的庫與 APP 或其 Secrets（刪 Secrets 後按 Reboot app）。
- 首次啟用要看到**第二次**自動更新成功，才算「NAS 更新後自動同步」。啟用時 SPEC 8.5 要同步。
- 未實測：有資料列的部署檔寫入、`deploy-on`、APP 以權杖讀取、workflow、Streamlit 私有庫部署與自動更新。
