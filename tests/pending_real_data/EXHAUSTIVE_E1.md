# E1 不需歷史的條件：整個樣本空間精確比對（T-50）

檢查：`tests/unit/test_engine_exhaustive.py`（CI 內執行，不另跑腳本）。本頁不改變清冊任何一項的列類與[數量](README.md)；下列一律只算「部分」，待 L-A07 稽核。

## 做法
- 參考實作依 SPEC 0、1.2、5.3 寫成逐欄算術，不匯入 `combos`、`filters`、`relax`、`verify`。作者寫前讀過引擎程式（介面所需），獨立性請稽核判定。
- 輸入只有規則、合法參數與全部組合；無開獎紀錄、無上一期、無替身。
- C(38,6)=2,760,681 與 C(49,6)=13,983,816 全部逐列：引擎列舉順序與遮罩；S02～S05、S08～S12 篩選（P 85 組、L 87 組參數：預設、合法範圍邊界、放寬會到的值；S04、S09、S10 全部取值）；部分組數另以組合公式核對。
- 預設放寬鏈每一階（P 31、L 32 階）：`CandidateBuilder` 的 F 位元、各條件通過數、列數與參考一致。
- SPEC 5.3 的 13 條放寬步（只比參數）。
- 33 個合法 `generate` 請求：H1～H6、跨組零重疊、每注通過參考條件、`verify_tickets` 無違規、暫停清單、放寬紀錄逐步符合 SPEC、鎖定與嚴格不動、每個放寬步之前的無解由參考 F 佐證（證明 1、3、4）、診斷與 `count_passes` 組數。

## 結果
基準 `b7b8396`、Python 3.12.3、NumPy 2.5.3、4 核：引擎與參考**零差異**。
- 單獨執行：P 全空間約 3.4 秒（峰值 160 MB）、L 約 19 秒（526 MB）、請求核證約 18～23 秒。
- `tools/run_tests.py`：加入前 55 秒，加入後 66～72 秒；限 2 核 95 秒（CI 上限 10 分鐘）。
- 一次性靈敏度確認（暫存副本，不在 CI）：和值上界差一、區段邊界、連號、漏列舉、放寬步幅、跨組移除相交各改壞一處，均被擋下。

## 對應清冊（原檢查 → 本檢查涵蓋到哪裡）
| 原檢查 | 涵蓋 | 仍缺 |
|---|---|---|
| properties `PredicateAgreementTest.test_random_parameters` | 部分：9 條件、整個空間、固定合法參數 | 隨機參數、S01／S06／S07／S13／S14、與 `verify` 逐列一致 |
| properties `InvariantTest.test_full_disjoint_sets_over_seeds`、`test_without_disjoint_constraints`、`test_h6_off_keeps_h4` | 部分：無上一期，種子 0、1、2³²−1 | 原輸入含上一期（S01、S14 啟用） |
| properties `InvariantTest.test_all_fourteen_conditions_with_abstract_history` | 部分：14 條件中 9 條 | 其餘 5 條 |
| properties `SizeAndHotColdTest.test_big_numbers_start_above_24_and_19` | 部分：S05 門檻與邊界 | 原請求輸入 |
| properties `CacheTest.test_only_the_changed_condition_is_evaluated_again` | 部分：跨放寬階重用後 F 仍正確 | 只重算改動條件的觀察 |
| solving `RelaxTest.test_all_conditions_locked_out_of_reach` | 部分：鎖定 S05 不放寬 | 原請求輸入 |
| solving `VerifierTest` 四項 | 部分：只有正向（引擎產物無違規） | 違規須被抓到的各分支 |

未涵蓋：golden 位元一致、shared_bitmaps 跨請求、contract 與 counts 的歷史條件、`WeightTest` 全部、熱冷號、時間／節點上限、不合法參數拒絕、證明 5。

## 仍需真實歷史（S01、S06、S07、S13、S14）
加權與鄰號、冷熱排序與同分、遺漏期數與 `never_seen`、共現上限、上期重號、這五條在有資料時的放寬效果與 F、14 條全開的 `verify_tickets`。本頁只核對其放寬參數步與缺資料時的暫停。
