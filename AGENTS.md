# AGENTS｜AI 入口

本檔只是啟動索引，不是另一份治理或授權。

## 開工必讀
一律以 `next` 為工作基準（`main` 是發布版）。CHECKPOINT 以 `next` 上的為準，租約與待審 PR 由 `python3 tools/status.py` 產生。

1. [CONSTITUTION](CONSTITUTION.md)
2. [CHECKPOINT](CHECKPOINT.md)（目前狀態與任務池）
3. [Issue #1](https://github.com/Wen-2027/LOTTO_STUDIO/issues/1) 最新留言：執行 `python3 tools/status.py --rulings`（讀完全部分頁，列出尚未具名回覆的 L-A00 留言）。開工、每次事件喚醒、回答「最新指令」前都先執行，不憑摘要或記憶。裁示只以此法讀、按留言 ID 回覆（首行 `[L-A04][ACK`），不按時間篩選（12-30 漏讀 8209865641 即因此）
4. [GOVERNANCE](GOVERNANCE.md)、[AGENT_ASSIGNMENT](AGENT_ASSIGNMENT.md)、[SPEC](SPEC.md)、[BLUEPRINT](BLUEPRINT.md)
5. 依任務讀 [ARCHITECTURE](ARCHITECTURE.md)、[UI_UX](UI_UX.md)、[DECISION_LOG](DECISION_LOG.md)（歷史裁示只依「效力」欄所列仍有效部分引用）

## 遇拒即停（所有角色與子代理）
網路、API 或權限被拒（403 等）即停止並回報，不改走其他途徑；儲存庫範圍外內容先呼叫 `add_repo`（[GOVERNANCE](GOVERNANCE.md) 第 3.1 節）。

## 回報格式
角色、基準 SHA、實讀檔案、結果、證據、未驗項、阻塞、下一步。分開寫事實、推論、未核實。一律繁體中文。

## 檢查指令
```bash
python3 tools/check_repo.py
python3 tools/run_tests.py
python3 tools/status.py --claim T-NN L-AXX "範圍"  # 取租約：先核任務列，發出後回讀
python3 tools/status.py --submit T-NN PR號  # 送審登記：在施工分支執行，提交、遠端與 PR head 一致才釋放
```
