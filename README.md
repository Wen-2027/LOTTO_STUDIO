# LOTTO_STUDIO
大樂透與威力彩智慧選號、歷史統計分析及 Streamlit 平台

**狀態：內部 Beta，尚未公開部署。程式在 `next` 分支；本庫不含任何開獎資料。進度見 [CHECKPOINT](CHECKPOINT.md)。**

本專案不保證中獎，任何選號方式都不會提高單注中獎機率。

## Beta 使用說明
頁面最上方的單選鈕切換頁面。

| 可做的事 | 怎麼做 |
|---|---|
| 選號 | 選彩種、注數與模式，視需要調整條件面板，按「產生號碼」 |
| 使用上期號碼 | 手動輸入上一期開獎號碼（標示「使用者輸入」），相關條件才會生效 |
| 看條件有多嚴 | 按「計算通過比例」（大樂透可能需要十幾秒） |
| 保存設定 | 「個人設定檔」下載與匯入（JSON） |
| 保存選號 | 結果下方「存入我的紀錄」，再下載 JSON 或 CSV；重新整理頁面後紀錄會消失 |
| 對獎 | 自行輸入開獎號碼與自己的號碼 |

- 尚未啟用（缺開獎資料）：統計、回測、資料健康，以及條件 S06、S07、S13。
- 結果上方若出現「部分結果」、放寬紀錄或暫停條件，請先閱讀再使用號碼。
- 多人同時使用時，可能只取得部分結果或取不到號碼，稍後再試。
- 伺服器不保存你的資料；請勿輸入個人敏感資訊。

### 在自己電腦執行
需要 Python 3.12，在專案根目錄執行：

```bash
pip install --require-hashes -r requirements.txt
```

```bash
streamlit run streamlit_app.py --server.address localhost
```

要使用本機私人開獎資料，啟動前將環境變數 `LOTTO_STUDIO_DATA_DIR` 設為 `scripts/data_cli.py` 的資料目錄；伺服器位址不是 `localhost`、`127.0.0.1` 或 `::1` 時不會載入。

AI 由 [AGENTS](AGENTS.md) 進入；目前進度見 [CHECKPOINT](CHECKPOINT.md)。本庫暫未授權（無 License）。
