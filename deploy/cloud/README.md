# 免憑證部署（D-094）

APP 不持有任何權杖或金鑰：私人資料庫用自己的 GitHub Actions 解密，產生只含程式與資料的 `app` 分支，Streamlit 從該分支部署。使用者只需登入。

## 資料流
NAS（不變）→ 私人庫 `main` 的 `draws.lsbundle` → `publish-app` workflow（解密、驗簽、檢查）→ 同庫 `app` 分支 → Streamlit 自動更新。

## 一次性管理端設定（啟用；完成前現行瀏覽器直讀不受影響）
1. 私人庫加入 `.github/workflows/publish-app.yml`（範本 [`publish-app.yml`](publish-app.yml)，`TOOL_SHA` 換成通知的版本）。
2. 私人庫 Settings → Secrets and variables → Actions → 新增 `LOTTO_BUNDLE_KEY`（解密金鑰）。
3. 私人庫 Actions → `publish-app` → Run workflow；完成後應有 `app` 分支。
4. Streamlit：刪除現有 APP，改由私人庫、分支 `app`、`streamlit_app.py`、Python 3.12 部署；Secrets 留空；Share 只加自己。部署私有庫前需在 Streamlit 授權 GitHub 私有庫。

## 邊界
- **APP 必須維持私人**：部署內是解密後的開獎事實。
- Streamlit 的 GitHub 授權使用 `repo` 範圍，涵蓋該帳號所有私有庫（[官方說明](https://docs.streamlit.io/deploy/streamlit-community-cloud/status)）；撤銷：GitHub → Settings → Applications。
- 私人庫的寫入權杖（NAS）可改寫 `app` 分支，下一次 workflow 會覆蓋；它沒有 workflow 權限，改不了 workflow。此權限未在實機核對。
- Actions 免費額度內（每次約一分鐘）；未實測。
- 停用：刪除 `LOTTO_BUNDLE_KEY` 與 `app` 分支，並刪除該 APP。
