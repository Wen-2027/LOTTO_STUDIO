# 免憑證部署（D-094、D-097、D-101）

**狀態：未啟用；下列方案 A、C 只靠平台私人名單把關，A 另把明文放第二庫，依 [L-A00 8151967620](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8151967620) 不得啟用。T-132 起 APP 沒有 Owner 驗證就不讀部署檔、不用權杖（該驗證未啟用），下列步驟照做也不顯示資料。比較與現況見文末「T-128」。** 訪客只需登入，不輸入權杖或金鑰。**GitHub 上不存放資料包金鑰或簽章秘密**，APP 也不持有它們。

## 看雲端跑的是哪一版（T-238）
「資料健康」頁最上方一行「程式版本：commit …｜程式指紋 …」（各取前 12 碼）；沒有開獎資料的裝置也看得到。不起子行程、不連網。

- **commit**：讀伺服器上 `.git` 的 `HEAD`（分支檔、`packed-refs`、分離 HEAD、worktree）。沒有或讀不懂顯示「讀不到」。Community Cloud 是否留有 `.git` 未核實。
- **程式指紋**：不靠 `.git`。`streamlit_app.py`、`requirements.txt`、`.streamlit/config.toml` 與 `src/lotto_studio/` 下所有 `.py`、`.js`，依相對路徑（`/` 分隔）排序，逐檔把「路徑、NUL、長度、NUL、內容」餵入 SHA-256；內容的 CRLF 一律當 LF（Windows 取出的檔案算出同值），其他位元組照原樣。文件、測試、`scripts/`、`deploy/`、私人資料與 Secrets 不算。
- **期望值**：工程端在乾淨的發布版取出目錄執行（只需 Python，不裝套件；多放的 `.py`／`.js` 會改變指紋），把印出的一行附在發布回報：

```bash
git checkout <發布版 SHA>
python3 -I -B src/lotto_studio/version.py
```

`main` 的合併提交要在合併後才知道；指紋只看檔案內容，合併前就能算。也可在後面加另一個取出目錄的路徑。

判讀：指紋相同＝伺服器上的程式檔與該版相同（commit 不同而指紋相同＝只差不計入的檔案）；指紋不同＝不是該版；整行沒有＝雲端早於含本功能的版本，或頁面沒開成。指紋依伺服器**磁碟上**的檔案；平台更新後舊模組是否仍在記憶體未核實，有疑問時在 Streamlit 按 Reboot app 再看。

## 方案 A：沿用現有帳號（不採：須每 90 天人工換權杖，D-101）
NAS（`a2e71a7` 起，不必再升級）把「公鑰＋簽章後的整理資料」寫入 Owner 帳號下**第二個私人庫**的 `private_data/draws.signed`；現有私人 APP（部署自公開庫 `main`）用**只能讀那一個庫**的權杖取回、驗簽、顯示，只在該連線記憶體留 10 分鐘。

- 部署授權與資料讀取分開：Streamlit 只連公開庫時用預設授權，不需要能讀私人庫的 `repo` 權限（[官方說明](https://docs.streamlit.io/deploy/streamlit-community-cloud/status)）；讀資料靠 Secrets 裡的專庫唯讀權杖。
- **代價**：Streamlit 條款要求交給平台的密鑰至少每 90 天更換。APP 權杖到期日設 90 天，到期前在 GitHub 按 Regenerate、把新值貼進 Secrets（約幾分鐘）。沒換就讀不到資料，畫面會顯示原因；不會顯示舊資料。平台沒有自動更換的介面。
- 資料在該私人庫是**可讀**的（不含原始下載檔）；NAS 到它只靠 TLS、不另加密。D-097 原批准的存放位置是隔離帳號，改放主帳號須 Owner 同意。
- 不需要 GitHub Actions 或其 Secrets。

### 步驟

> **警告：步驟 3、4、6 不要執行。** 特別是不要在現有 APP 的 Secrets 填任何 `LOTTO_STUDIO_APP_*`（`LOTTO_STUDIO_APP_REPO`、`LOTTO_STUDIO_APP_TOKEN`，只填其中一個也一樣）：APP 會改走伺服器端資料路徑，而 Owner 驗證未啟用，結果是**拒絕顯示任何資料，連現在使用中的瀏覽器直讀也一起停用**。已經填了就刪掉這兩項，再按 Reboot app。

1. 建立**私人**庫（例如 `lotto-app-data`），勾選「Add a README file」。
2. 建兩個 fine-grained 權杖，都只選這一個庫：**NAS 寫入**（Contents 讀寫、不到期；只存 NAS）與 **APP 唯讀**（Contents 唯讀、90 天）。
3. **不要執行。**（原為「NAS 啟用寫入」）已停用（T-146），`install.py deploy-on` 一律拒絕；簽章分離啟用前不得寫出未加密資料。
4. **不要執行。**（原為在現有 APP → Settings → Secrets 填入部署庫名稱與唯讀權杖）`LOTTO_STUDIO_APP_REPO`、`LOTTO_STUDIO_APP_TOKEN` 一項都不要填，理由見本節開頭警告。
5. 確認 Share 仍只有 Owner，未登入視窗打不開。GitHub「Settings → Applications → Authorized OAuth Apps → Streamlit」若顯示可完整控制私人庫（本方案不需要，且 L-A00 不接受廣泛授權）：先查 Streamlit 上有沒有部署自私人庫的其他 APP（含其他專案）。**有就不要撤銷，只回報**；沒有才在該頁按 Revoke、回 Streamlit 重新連接（能否只授予公開庫未核實），確認 APP 正常並回報。
6. **不要執行。**（原為資料正常後刪除 `lotto-app-read` 權杖）現行瀏覽器直讀用的讀取權杖就是這個名稱（見 [NAS 文件](../nas/README.md)），刪掉就讀不到資料。

## 方案 C：隔離帳號（零密鑰、免定期維護；2026-12-26 起 L-A04 建議）
NAS 同樣寫入私人部署庫，但該庫屬另一個只放部署庫的帳號，APP 就部署自它，資料隨部署提供，Secrets 留空。程式碼由庫內的 [`sync-app.yml`](sync-app.yml) 每日自本公開庫鏡像。

1. 建立隔離帳號（已有另一個免費 machine account 者不得再開；另一個 email、兩步驟驗證；GitHub 服務條款 B.3〔2026-04-27 版〕：每人另可有一個免費 machine account，且該帳號「used exclusively for performing automated tasks」。本方案日常只有自動化寫入、鏡像與部署，檢視 APP 用您自己的身分；但以它登入做一次性設定是否符合，條款未明說，屬解讀、非法律意見），其下建私人部署庫，加入 `.github/workflows/sync-app.yml` 執行一次。
2. 以該帳號建 fine-grained 權杖（只選此庫、Contents 讀寫、不到期），NAS 寫入同樣**已停用（T-146）**。
3. 以該帳號建新的 Streamlit 帳號，部署該庫 `main`、`streamlit_app.py`、Python 3.12，Secrets 留空，Share 只加 Owner。授權時瀏覽器只能登入隔離帳號。

組織不能代替隔離帳號：`repo` 授權跟著授權者走。Streamlit 對同一人持有第二個帳號的規定未核實。

## 邊界
- **APP 與寫入目的庫必須維持私人**。看得到資料的人由 Streamlit 檢視者名單決定。撤銷 APP 唯讀權杖（方案 A）最遲 10 分鐘後讀不到。NAS 寫入前確認目的庫自稱私人。
- APP 端驗簽只防損壞（公鑰與資料同檔）；誰能寫該庫決定來源。方案 C 的 NAS 權杖可改部署庫的程式（改不了 workflow），下次同步會鏡像回公開版本。方案 A 的程式來自公開庫 `main`，能併入者即能讀到 Secrets 內的唯讀權杖。
- NAS 到部署庫這一路**不另加密**：傳的是簽章明文，只靠 HTTPS（TLS）。
- T-146 起 NAS 端不寫部署檔：`deploy-on` 拒絕，舊設定忽略（本文其餘寫入敘述是停用前的設計）。回到較舊版本則舊行為恢復。
- NAS 若退回 `befb076`，舊版不使用部署設定、`publish-off` 也不會清它：到 GitHub 刪掉部署庫權杖。
- 目的庫累積歷史；停用或權利人主張時：`publish-off`（或刪權杖）、刪整個目的庫與 APP 或其 Secrets（刪 Secrets 後按 Reboot app）。
- 首次啟用要看到**第二次**自動更新成功，才算「NAS 更新後自動同步」。啟用時 SPEC 8.5 要同步。
- 未實測：有資料列的部署檔寫入、APP 以權杖讀取、workflow、Streamlit 私有庫部署與自動更新。

## T-128 換裝置免輸入：方案比較與遷移（只有方案，未啟用）

密碼學基礎（現行推導、第 5 版簽章、持有表、防回退、Owner 驗證閘、威脅表）見 [ARCHITECTURE 3.2](../../ARCHITECTURE.md)。

### 現行限制（先讀）
- [L-A00 8139292526](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8139292526)：只准無產品秘密的通行密鑰可行性探測；不得放寬 D-081／D-106、把密文寫 Secrets 或批准密碼管理器同步產品秘密；**通過探測才提出具體架構**，不提前請 Owner 核准。
- [L-A00 8141537277](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8141537277)：**完整通行密鑰架構停置**（非取消需求）；Secrets／密碼管理器產品秘密同步與區網入站埠邊界不放寬；無新事證不重送舊選項或要求 Owner 決定。
- [L-A00 8151967620](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8151967620)：要求準備簽章私鑰分離、單庫唯讀、Owner 明確驗證的可逆方案；**沒有解除上述停置與限制**；信任邊界實際變更與外部秘密設定前須 D2。

**因此目前沒有可提請裁定的「換裝置免輸入」方案**：維持甲（每台裝置貼一次），目標如實記未達。本次只推進簽章私鑰分離。

### 通行密鑰探針現況
- `ui/passkey_probe.py`＋`passkey_probe.js`（`?probe=passkey`），已發布 `main`＝`68e930d`（[PR 259](https://github.com/Wen-2027/LOTTO_STUDIO/pull/259)）。只用拋棄式測試密鑰；回報 rpId、外框、PRF 有無、兩次是否一致、可否同步、第二裝置比對碼（[D-108](../../DECISION_LOG.md)；手機用系統 PIN／螢幕解鎖密碼，[8139429298](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8139429298)）。
- **實機沒做過，沒有任何實機回報。**只有 L-A07 的 [Chromium 虛擬驗證器預查](https://github.com/Wen-2027/LOTTO_STUDIO/pull/257#issuecomment-8140163408)（不是驗收）。實機探測是日後單次可選動作，本方案不要求 Owner 操作。
- **12-29 18:34 手機實機（[L-A00 轉述](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8182618540)）**：手機瀏覽器仍要求輸入權杖與金鑰，D-094／D-106 目標未達；差額查核無新證據。解除條件：Owner 可選做一次上述無秘密 PRF 實機探測，通過後才提出架構（D2／D3）；或平台出現新能力。不採已否決方案，不要求重新貼憑證。

### 比較
**(a) 通行密鑰／WebAuthn PRF：停置中的候選，探測通過才提出。**
- 原理層級：裝置以螢幕解鎖完成使用者驗證，取得同一通行密鑰的固定 PRF 值，用來解開或推得瀏覽器端金鑰；若成立，新裝置只需解鎖、不貼秘密。
- 停置原因：實機結果為零；跨裝置要靠密碼管理器同步產品秘密（[A08 評估 8140554474](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1#issuecomment-8140554474)）；密文沒有合規存放處。簽章分離只解掉「取走解密金鑰即可偽造」這一項。
- 具體架構、首次設定與 Owner 步驟：依限制不在此提出。改用 assertion 只做身分驗證、或由 PRF 推得解密私鑰的變形，同屬通行密鑰架構，一併停置。

**(b) 平台登入**
- **B1 只靠私人 APP 名單**：8151967620 禁止當唯一一道；`st.user` 自 1.42 起不帶 Community Cloud 帳號（`ui/remote.py` 說明），程式核不到人。不採。
- **B2 `st.login`（OIDC）供程式核對身分**：只回答「是誰」，不提供解密能力。流程：OIDC 授權碼流程，Authlib 驗 ID token，身分寫入簽章（不加密）cookie。程式閘見 ARCHITECTURE 3.2。
  - 套件原始碼（1.69.0）：需 `[auth]` 的 `redirect_uri`、`cookie_secret`、`client_id`、`client_secret`、`server_metadata_url`（`auth_util.py`）；需 Authlib≥1.3.2（BSD-3，`requirements.txt` 未列）；cookie 30 天、未設 `Secure`；註解顯示 Community Cloud 代理對 cookie 有放行清單；嵌入式 APP 不支援登入。現行 APP 偵測到 `[auth]` 即停用遠端資料（`ui/remote.py`）。
  - 未核實：Community Cloud 私人 APP 疊 `st.login` 能否運作、外框是否算嵌入；GitHub 能否當 OIDC 供應者（套件只收 OIDC）；Owner 是否已有可用帳號（沒有即不可行，不得新開）；供應者端步驟與費用。
  - 要先在平台設定外部秘密，依 8151967620 須 D2 核對證據；證據未齊，本次不提請。

**(c) C：伺服器端金鑰，以 B2 把關（乙的變形）。屬放寬 D-081 ① 與 D-094／D-106，只列比較，不提請裁定。**
- 原理：NAS 以伺服器專用的新 D 另寫一份 S 簽章的密文到**同一個**私人庫；APP 過身分閘後用單庫唯讀權杖 GET、解密、以釘選 V 驗簽；不持有 S、K、寫入權杖。
- 新裝置：平台登入＋OIDC 登入，不貼任何東西。
- 風險：平台端取得讀取能力（不能偽造）；權杖、D、client secret、cookie secret 共 4 個秘密依條款最長 90 天人工更換；D 同時在 NAS 與平台，是否違反「不與他處共用」不明。
- 尚缺：B2 各未核實項；`githubstore.GitHubReader` 目前只讀部署檔。

**(d) 其他**
- 舊裝置配對新裝置（ECDH 加密後經伺服器轉交、核對短碼）：須舊裝置在手，仍要先重貼一次改存可匯出形式；唯一裝置遺失即無效。不建議。
- GitHub 裝置授權流程（打一次短碼取短效權杖）：平台行為未核實（官方文件被拒），權杖到伺服器，解密金鑰仍無解。不提。
- 已排除：密碼管理器自動填入秘密（D-106）、區網／NAS 直連（D-044、8141537277）、密文放公開庫（CONSTITUTION 1、5）、第二庫放明文或現行 K 上伺服器（8151967620）。

### 合規對照
| 方案 | 新裝置要輸入 | 現行限制 | 目前狀態 | 費用 |
|---|---|---|---|---|
| 甲（現行） | 貼權杖與金鑰 | 符合；免輸入未達 | 使用中 | 零 |
| 通行密鑰各變形 | 不用（未證） | 停置；牴觸 D-106／8139292526 | 探測通過才提出 | 零（未證） |
| B1 只靠名單 | 不用 | 8151967620 不符 | 不採 | 零 |
| C（配 B2） | 不用（未證） | 須放寬 D-081 ①、D-094／D-106 | 不提請 | 零（需既有帳號；供應者費用未核實） |
| 舊裝置配對 | 不用（須舊裝置） | 秘密密文經伺服器，須裁解釋 | 不建議 | 零 |

### 手機、撤銷與輪替
- **已可證**：私人單庫、單庫唯讀權杖（`owner_pc.py check-store` 可驗不能寫）、APP 設定。官方文件站被拒，Secrets 保存與存取權、私人 APP 管理權、權杖到期行為一律未核實。條款 90 天見 ARCHITECTURE 3.1。
- **手機**：以系統瀏覽器開啟（內嵌瀏覽器分開保存）；不要求指紋，APP 不設裝置密碼欄。

| 事件 | 動作（之後確認訪客、登出、舊權杖看不到資料） |
|---|---|
| 裝置遺失、權杖或金鑰外洩 | 照 `deploy/nas/README.md`「懷疑洩漏」：撤銷並更換權杖與金鑰；調高最低時間；已讀走的收不回 |
| 懷疑 S 外洩（分離後） | NAS 產新 S→程式加新 V（PR＋稽核）→NAS 切換→移除舊 V、調高最低時間 |

### 簽章私鑰分離：遷移與回復（步 2 起須 D2＋L-A07；舊裝置不必重貼）
| 步 | 做什麼 | 回復 |
|---|---|---|
| 1 | 開發備包（預設不作用）併入並稽核 | 還原 PR |
| 2 | NAS 升級、`sign-key` 產 S、印出 V；V 寫進程式；APP 先發布「第 4、5 版都收」 | NAS 回前版；還原 PR |
| 3 | NAS 改以 S 簽第 5 版、仍用 K 加密；比對一次取回 | NAS 改回第 4 版（APP 仍收） |
| 4 | APP 只收第 5 版；最低時間設為第一份第 5 版時間（此後 K 不能偽造） | 先還原 APP 版本，再回 NAS |

換新的加密金鑰 D 須每台裝置重貼，本次不做；只有日後伺服器端路徑另經裁定才需要。

### 開發備包（T-130、T-132；不啟用）
**已寫**（現行路徑不引用；合併本身不改變正式行為）：
- `data/bundle5.py`：第 5 版產生與讀取、簽章私鑰建檔與載入。釘選清單 `PINNED` 為空＝一律拒收；最多兩把；拒收第 3、4 版與由資料包金鑰衍生的公鑰；防回退用最低時間。
- `scripts/sign_key.py`：`new`／`public`，只印公鑰；拒絕覆寫與放進儲存庫。**現在不需要執行。**
- `ui/owner_gate.py`：Owner 驗證閘，`ENABLED=False`。`ui/deploy_data.py` 先過閘才讀（保留路徑而非移除：改動小、既有檢查不必刪）。
- 回復：還原本次提交即可，沒有資料、秘密或設定遷移。

**未接線（步 2～4，須 D2）**：NAS 建鑰指令與 `config/sign.key` 唯讀掛載、`publish.py` 改用 `bundle5.pack`、填入 `PINNED`、`ui/remote.py`／`remote.js` 收第 4、5 版、`owner_pc.py`／`data_cli.py unpack` 還原第 5 版、切換後停收第 4 版。啟用 Owner 閘另需 `[auth]` 秘密、Authlib、登入按鈕，並處理 `remote.py` 遇 `[auth]` 停用直讀。

### 要 D2 裁定
是否准做簽章私鑰分離（步 2～4：NAS 升級與 `sign-key`，公鑰釘在程式）？建議准：單獨就降低偽造風險，舊裝置不受影響。
