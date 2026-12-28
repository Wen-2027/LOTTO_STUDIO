# 免憑證部署（D-094、D-097、D-101）

**狀態：未啟用；下列方案 A、C 只靠平台私人名單把關，A 另把明文放第二庫，依 [L-A00 8151967620](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8151967620) 不得啟用。現行方案見文末「T-128」。** 訪客只需登入，不輸入權杖或金鑰。**GitHub 上不存放資料包金鑰或簽章秘密**，APP 也不持有它們。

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

## T-128 換裝置免輸入：方案比較與遷移（只有方案，未啟用）

密碼學基礎（現行推導、第 5 版簽章、持有表、防回退、驗證閘、威脅表）見 [ARCHITECTURE 3.2](../../ARCHITECTURE.md)。裁定依據：[L-A00 8151967620](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8151967620)。

**意向（2026-12-28 派工轉述；Issue #1 尚無紀錄，不作 D2 裁定）**：Owner 傾向「乙」（雲端只放唯讀權杖），不要換手機、換電腦輸入權杖，想改用其他方式驗證。原「乙」（明文第二庫＋只靠平台名單）依 8151967620 不得啟用；合規且最接近的是下列 D1（雲端只有唯讀權杖、零金鑰），建議的 A 更保守（雲端沒有可用秘密）。

### 通行密鑰探針現況
- 做了什麼：`ui/passkey_probe.py`＋`passkey_probe.js`（`?probe=passkey`），已發布 `main`＝`68e930d`（[PR 259](https://github.com/Wen-2027/LOTTO_STUDIO/pull/259)）。只用拋棄式測試密鑰；回報 rpId、外框、PRF 有無、兩次是否一致、可否同步、第二裝置比對碼。授權範圍：[D-108](../../DECISION_LOG.md)（[8139292526](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8139292526)、[8139429298](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8139429298)：手機無法用指紋，用系統 PIN／螢幕解鎖密碼）。
- 結果：**實機沒做過，沒有任何實機回報**（[8141537277](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8141537277)：實機 PIN、rpId／外框、跨裝置、清理仍 NV）。只有 L-A07 的 [Chromium 虛擬驗證器預查](https://github.com/Wen-2027/LOTTO_STUDIO/pull/257#issuecomment-8140163408)（技術預查，不是驗收）。

### (a) A：通行密鑰 PRF 解開「權杖＋D」（建議首選）
- **原理**：`p = HMAC-SHA-256(CredRandom, SHA-256("WebAuthn PRF" ‖ 0x00 ‖ s1))`（本庫 [8136666346](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8136666346) 所記，本次未對規格重核）；`Kw = HKDF-SHA-256(p, salt=s2, info="lotto-wrap-v1")`；`密文包 = s1‖s2‖iv‖AES-256-GCM_Kw(iv, {唯讀權杖, D}, AAD=版本‖rpId‖憑證 ID)`。密文包、憑證 ID、通行密鑰公鑰寫進平台設定。
- **驗身**：每個新連線，伺服器出一次性隨機挑戰；瀏覽器 `get()`（`userVerification: required`，同一次取得 PRF）；伺服器以固定公鑰驗 assertion（type、challenge、origin、rpIdHash、UP／UV、簽章）通過才交出密文包。**PRF 值不送伺服器。**瀏覽器解開後沿用現行直讀 GitHub 路徑；權杖與 D 只留在記憶體（D 匯入為不可匯出），不再常駐裝置。
- **首次（全部裝置只做一次）**：在任一裝置建立通行密鑰、貼權杖與 D 一次，頁面在瀏覽器內產生密文包；把密文包與兩個公開值貼進 Secrets。
- **新裝置**：平台登入→按「用螢幕鎖解鎖」。不貼任何東西。前提是通行密鑰已同步到該裝置；沒同步的電腦掃 QR 借手機（跨裝置是否回 PRF 未驗），再不行走甲。
- **與 8136666346 的差別**（L-A07 原判 NOT VERIFIED）：簽章已分離，取走 D 不能偽造；建立時須再貼一次已寫明；伺服器增加明確驗身。
- **尚缺**：實機探針（Android 手機、常用電腦）；D2 放寬 D-106／D-108；密文放 Secrets 是否算「提供給平台的密鑰」（90 天條款）不明；rpId 綁 APP 網址（改名即失效，刪 APP 前先刪通行密鑰）。
- **風險**：見威脅表；惡意頁面版本在解鎖一次後可取走權杖與 D（現行只能用金鑰、匯不出）。通行密鑰全失不會遺失資料：重建密鑰與密文包即可。

### (b) 平台登入
- **B1 只靠私人 APP 名單**：8151967620 明文禁止當唯一一道；`st.user` 自 1.42 起不帶 Community Cloud 帳號（`ui/remote.py` 說明），程式核不到人。不採。
- **B2 `st.login`（OIDC）供程式核對身分**：只回答「是誰」，不提供解密能力，需配 C（或 A）。流程：OIDC 授權碼流程，Authlib 驗 ID token，身分寫入簽章（不加密）cookie。程式閘：`is_logged_in` 為真且 `iss`＋`sub` 等於平台設定的 Owner 值（不入庫）；`iat` 逾 7 天要求重登；設了 `server.trustedUserHeaders` 即拒絕（該標頭會覆蓋身分）。
- **套件原始碼已見（1.69.0）**：需 `[auth]` 的 `redirect_uri`、`cookie_secret`、`client_id`、`client_secret`、`server_metadata_url`（`auth_util.py`）；需 Authlib≥1.3.2（BSD-3，`requirements.txt` 尚未列）；cookie 30 天、未設 `Secure`；註解顯示 Community Cloud 代理對 cookie 有放行清單；說明寫嵌入式 APP 不支援登入。
- **未核實**：Community Cloud 上私人 APP 疊 `st.login` 能否運作、外框是否算嵌入；GitHub 能否當 OIDC 供應者（套件只收 OIDC）；Owner 是否已有可用的 OIDC 帳號（沒有即不可行，不得新開）；供應者端設定步驟與費用。

### (c) C：伺服器端金鑰，以 B2 把關（乙的變形）
- **原理**：NAS 另寫 `draws-app.lsbundle`（同一份 S 簽章明文，以伺服器專用 D 加密）到**同一個**私人庫。APP 先過 B2 閘，再用單庫唯讀權杖 GET、用 D 解密、用釘選 V 驗簽、查最低時間與內容；只放該連線記憶體、10 分鐘重讀。不得持有 S、K、寫入權杖。
- **首次**：登記 OIDC client、貼 `[auth]` 與 Owner 身分值（先只驗身分），再貼唯讀權杖、D、最低時間。
- **新裝置**：平台登入＋OIDC 登入（裝置上多半已登入該帳號）。不貼任何東西。
- **風險**：平台端取得讀取能力（不能偽造）；4 個秘密（權杖、D、client secret、cookie secret）最長 90 天人工更換；D 同時在 NAS 與平台，是否違反條款「不與他處共用」不明。
- **尚缺**：B2 各未核實項；`githubstore.GitHubReader` 目前只讀部署檔；D2 放寬 D-081 ①、D-094／D-106。

### (d) 其他
- **D1 通行密鑰推得解密私鑰＋雲端只有唯讀權杖**：`sk = HKDF-SHA-256(PRF, info="lotto-recipient-v1")` 作 X25519 私鑰；裝置只交出公鑰給 NAS；NAS 以 HPKE 型式（一次性 X25519→HKDF→AES-256-GCM）對公鑰加密（鎖定的 cryptography 51.0.1 內含 `hpke` 模組）；伺服器驗 assertion 後讀密文轉給瀏覽器解密。沒有任何解密秘密需要複製或貼上，雲端零金鑰。首次：建密鑰、公鑰貼到 NAS 與 Secrets、權杖貼 Secrets；新裝置：解鎖。缺點：可用的權杖在伺服器（放寬 D-081 ①、90 天換一次）、新資料包格式、瀏覽器 X25519 支援未核實。只有「密文放 Secrets」被否時才用。
- **D2 用 assertion 取代 OIDC 來把關 C**：少 client secret、cookie secret、Authlib 與供應者設定；代價是自寫驗章閘，稽核面較大。
- **D3 舊裝置配對新裝置**（ECDH 加密後經伺服器轉交，核對短碼）：須舊裝置在手、仍要先重貼一次改存可匯出形式；唯一裝置遺失時無效。不建議。
- **D4 GitHub 裝置授權流程**（打一次短碼，取短效權杖）：各項平台行為未核實（官方文件被拒），且 D 仍要另外解決。暫不採。
- **已排除**：密碼管理器自動填入秘密（D-106）、區網／NAS 直連（D-044、8141537277）、密文放公開庫（CONSTITUTION 1、5）、第二庫放明文與現行 K 上伺服器（8151967620）。

### 合規對照
| 方案 | 8151967620 | D-081 ① 秘密不到伺服器 | D-094／D-106 不輸入、不定期換 | D-106 不用密碼管理器同步 | D-108 範圍 | 費用 |
|---|---|---|---|---|---|---|
| 甲（現行，每裝置貼一次） | 符合（暫行） | 符合 | 不達標（要貼） | 符合 | 不涉 | 零 |
| A | 符合 | 僅密文經手，須裁解釋 | 不輸入；是否須定期換待裁 | **須放寬** | **須放寬**（密文放 Secrets） | 零 |
| D1 | 符合 | **須放寬**（權杖） | 不輸入；90 天換 1 個 | **須放寬** | 超出探測，須 D2 | 零 |
| C | 符合（分離＋新 D） | **須放寬** | 不輸入；90 天換 4 個 | 符合 | 不涉 | 零（需既有帳號；供應者費用未核實） |
| B1 | 不符 | 不定 | 不定 | 符合 | 不涉 | 零 |

### 平台要求、手機、撤銷與輪替
- **平台**：已在用或本庫可證的是私人單庫、單庫唯讀權杖（`owner_pc.py check-store` 可驗不能寫）、APP 設定。官方文件站被拒，Secrets 保存與存取權、私人 APP 管理權、權杖到期行為一律未核實。條款 90 天見 ARCHITECTURE 3.1。
- **手機**：以系統瀏覽器開啟（內嵌瀏覽器保存分開，通行密鑰可用性未驗）；使用者驗證交給系統，PIN／螢幕解鎖密碼即可，不強制指紋，APP 不設密碼欄。
- **撤銷／輪替**（完成後都要跑一次「訪客、登出、舊權杖看不到資料」）：

| 事件 | 動作 |
|---|---|
| 裝置遺失 | 撤銷唯讀權杖（10 分鐘內停讀）、換 D；A／D1 另在密碼管理器刪舊密鑰、建新密鑰、換平台公鑰與密文包；C 另換 `cookie_secret`（舊登入 cookie 失效）並於供應者登出該裝置 |
| 權杖或 D 外洩 | 撤銷、換新；調高最低時間；已被讀走的資料收不回，舊密文仍可用舊 D 解 |
| `client_secret` 外洩（C） | 供應者端換新、更新 Secrets |
| 懷疑 S 外洩（NAS） | NAS 產新 S→程式加新 V（PR＋稽核）→NAS 切換→移除舊 V、調高最低時間 |
| 定期（若裁定 90 天） | 平台上各秘密到期前換新，順手調高最低時間 |

### 遷移與回復（每步可停；步 1 起須 D2＋L-A07）
| 步 | 做什麼 | 回復 |
|---|---|---|
| 0 | Owner 一次性跑探針（手機：建立→驗證兩次；第二台：比對），回傳畫面紀錄（含網址，勿公開貼）後清除測試密鑰；送 D2 | 無變更 |
| 1 | 開發備包（預設不作用）併入並稽核 | 還原 PR |
| 2 | NAS 升級、`sign-key` 產 S、印出 V；V 寫進程式；APP 先發布「第 4、5 版都收」 | NAS 回前版；還原 PR |
| 3 | NAS 改以 S 簽第 5 版、仍用 K 加密；舊裝置不必重貼；比對一次取回 | NAS 改回第 4 版（APP 仍收） |
| 4 | APP 只收第 5 版；最低時間設為第一份第 5 版時間（此後 K 不能偽造） | 先還原 APP 版本，再回 NAS |
| 5A | NAS 以新 D 另寫第二檔（K 檔照寫）；建密鑰與密文包；驗收手機、電腦、訪客、撤銷 | 刪密文包設定，裝置照舊用 K 檔 |
| 5C | 先只設 `[auth]` 與 Owner 身分值驗登入閘；通過才加權杖與 D | 刪 Secrets、重啟、撤銷權杖、換 D |
| 6 | 連兩次自動更新成功後停寫 K 檔、撤銷舊瀏覽器權杖、清各裝置網站資料 | 重開 K 檔並在各裝置重貼（保存處的 K 此步之後再銷毀） |

**開發備包內容（本任務未寫程式）**：`data/bundle.py`、`publish.py`（第 5 版、釘選 V、第二檔）；`deploy/nas/`（`sign-key`、設定）；`ui/remote.py`、`remote.js`（收第 5 版、解鎖、驗 assertion 閘；走 C 時須放行 `[auth]`，現行一偵測到即停用遠端資料）；`owner_pc.py`、`data_cli.py unpack`（第 5 版）；移除 `ui/deploy_data.py` 與 `deploy-on` 路徑。測試只用抽象位元組與零列資料包（D-089）。

### 要 D2 裁定（一次列齊）
1. 是否准做簽章私鑰分離（步 2～4：NAS 升級與 `sign-key`，公鑰釘在程式）？建議准；單獨就降低風險，舊裝置不受影響。
2. A：是否准一把專用通行密鑰（會由密碼管理器同步）解開產品秘密，且其密文包放 Streamlit Secrets（放寬 D-106、D-108；認定 D-081 ① 與 90 天條款）？建議：探針通過後准。
3. 若 2 不准，C：是否准權杖＋新 D 放 Secrets、以既有 OIDC 帳號 `st.login` 把關，並接受最長 90 天人工更換（放寬 D-081 ①、D-094／D-106）？不接受即維持甲。
