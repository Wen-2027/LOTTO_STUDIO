# 免憑證部署（D-094、D-096）

**狀態：未啟用。** 解密後的資料持久存入部署庫尚未批准（[DECISION_LOG](../../DECISION_LOG.md) D-096）；批准與 L-A07 核證前不得設定密鑰或轉移資料。

APP 不持有任何權杖或金鑰，使用者只需登入。Streamlit 只連到一個**隔離的 GitHub 帳號**，看不到 Owner 帳號的任何儲存庫。

## 資料流
NAS（不變）→ Owner 私人庫的 `draws.lsbundle` → 該庫 `publish-app` workflow（解密、驗簽、檢查）→ 以單一庫部署金鑰推到隔離帳號的私人部署庫 → Streamlit 自動更新。

## 為何必須在部署庫放解密後的資料
APP 沒有秘密時，能讀到的只有：部署庫內容、公開網路、使用者輸入。使用者輸入已排除；公開網路只能放公開資料或沒有金鑰就打不開的密文；向任何第三方證明身分都需要交給平台一把密鑰。所以資料必須以可讀形式在部署庫，否則就得在 Streamlit 放密鑰（條款要求至少每 90 天更換）。

## 隔離帳號
GitHub 條款允許每人一個免費 machine account，「used exclusively for performing automated tasks」（`github/site-policy` `b9578b5`）。此帳號只放部署庫、只供部署使用。組織不能隔離：`repo` 授權跟著授權者的帳號走。

## 一次性管理端設定（批准後）
1. 建立隔離帳號（另一個 email、兩步驟驗證），其下建立私人部署庫。
2. 產生一對 SSH 金鑰：公鑰加到部署庫的 Deploy keys（勾寫入）；私鑰存成 Owner 私人庫的 Actions 密鑰 `LOTTO_DEPLOY_KEY`，本機副本刪除。
3. Owner 私人庫再加密鑰 `LOTTO_BUNDLE_KEY`、變數 `LOTTO_DEPLOY_REPO`，加入 [`publish-app.yml`](publish-app.yml)（`TOOL_SHA` 換成通知的版本），執行一次。
4. 以隔離帳號建立**新的** Streamlit 帳號（不更動原帳號的 GitHub 連線與其他 APP），部署該庫 `main`、`streamlit_app.py`、Python 3.12，Secrets 留空，Share 只加 Owner 的 email。用未登入的視窗確認打不開（舊 APP 的私人確認不能沿用）。
5. 新 APP 確認可用後刪除舊的 LOTTO APP；各裝置「登出並清除此裝置」，刪除 `lotto-app-read` 權杖。

## 邊界
- **保護只剩 Streamlit 的檢視者名單**：權杖撤銷、12 小時失效、「登出並清除此裝置」不再適用。部署內的 `verify_key` 與資料同放，APP 端驗簽只防損壞；來源真實性靠建置步驟。
- 建置拒絕比現行部署舊的資料包（只進不退），也拒絕公開的部署庫與程式中的符號連結。啟用時 SPEC 8.5 要同步。
- **APP 與部署庫必須維持私人**：內容是解密後的開獎事實與出處，不含原始年度檔。
- Streamlit 的 `repo` 授權只涵蓋隔離帳號（[官方說明](https://docs.streamlit.io/deploy/streamlit-community-cloud/status)）。
- 更換解密金鑰時，先清空部署庫：現行版本是舊金鑰簽的，建置會拒絕。
- 部署庫以一般提交累積歷史（不強制推送，避免 Streamlit 拉取失敗）；停用或權利人主張時：刪整個部署庫、密鑰與該 APP。
- 首次啟用要看到**第二次**自動更新成功，才算「NAS 更新後自動同步」。
- 公開庫 `main` 的程式會自動帶入部署；解密程式固定版本。
- 未實測：workflow、部署金鑰推送、Streamlit 私有庫部署與自動更新、Actions 用量。Streamlit 對同一人持有第二個帳號的規定未核實（條款頁未見相關字句）。
