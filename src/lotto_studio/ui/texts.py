"""User-facing wording (Traditional Chinese, Taiwan). No Streamlit, no engine calls."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

FOOTER = "本工具供統計與娛樂，不保證中獎、不提高單注中獎率，請理性投注。"
NO_DATA = "尚無通過品質檢查的資料"
NOT_ENABLED = "尚未啟用：缺開獎資料"
# T-230: while the browser's bundle is on its way nothing is known to be missing
LOADING = "開獎資料載入中"
LOADING_NOTICE = (f"{LOADING}：讀取、解密與伺服器驗證完成後本頁自動更新；"
                  "超過一分鐘仍未更新，請看上方「私人資料」的狀態。")
NO_DATA_NOTICE = ("**未設定開獎資料來源**　可用：策略選號、手動輸入上期號碼、通過比例、對獎（「我的購號」頁開啟，自行輸入號碼）。"
                  "尚未啟用（缺開獎資料）：歷史統計、策略回測、批次對獎、資料健康，以及 S06、S07、S13。")
# shown instead when the user has named a private data directory
LOCAL_DATA_NOTICE = ("**已指定本機資料目錄**　S06、S07、S13、歷史統計、策略回測、批次對獎、資料健康"
                     "依各彩種實際載入情形使用；其餘功能不需資料。")
# part of the set-up form (remote.py) when the data comes from the bundle the browser brings
REMOTE_DATA_NOTICE = ("僅限擁有者。設定一次，此裝置之後會自動讀取。資料包通過檢查後，S06、S07、S13、歷史統計、"
                      "策略回測、批次對獎、資料健康依各彩種實際載入情形使用；其餘功能不需資料，現在就能用。")
BUSY_NOTE = ("多人同時使用時，時間上限內可能只取得部分結果，或完全取不到號碼；"
             "回傳的號碼仍遵守全部硬性與鎖定條件，可稍後再試。")
USER_INPUT = "使用者輸入、未驗證"

# T-115: a download link lives in the server's memory, so a page left from before a restart
# still offers it and the browser only says the download failed (on_click="ignore": the
# click never reaches the server, which therefore cannot say anything itself)
DOWNLOAD_HINT = ("下載失敗或檔名是一串英數字：伺服器重啟後，舊畫面的下載連結會失效，請重新整理。"
                 "沒開啟「在這台裝置記住設定與紀錄」時，重新整理後紀錄與設定會消失，請先截圖。")# T-159: the same dead link under the research page's progress file
PROGRESS_DOWNLOAD_HINT = ("下載失敗或檔名是一串英數字：伺服器重啟後，舊畫面的下載連結會失效，請重新整理，"
                          "再按「計算條件評級」後重新下載（手邊有先前的進度檔可一併上傳，只算新增期別）。"
                          "沒開啟「在這台裝置記住設定與紀錄」時，重新整理後紀錄與設定會消失，請先截圖。")

# D-052: year boundaries joined on the data's own consistency, never an official check
CORROBORATED = "資料一致性佐證（非官方核實）"


def boundary_name(year: int) -> str:
    return f"民國 {year} 年底與次年之間"


def corroborated_notice(subject: str, years: Sequence[int]) -> str:
    return (f"{subject}含以「{CORROBORATED}」接合的跨年邊界："
            f"{'、'.join(boundary_name(y) for y in years)}。"
            "這些邊界未經官方開獎日程核實，「期間未確認」（GAP_UNVERIFIED）標記保留。")


def segment_name(years: Sequence[int]) -> str:
    """A segment with such a boundary is not called verified."""
    return "連續區段（含非官方核實的跨年接合）" if years else "已驗證連續區段"


def older_segments_notice(used: int, older: Sequence[int]) -> str:
    """What selection leaves out when the history is in several segments (SPEC 8)."""
    return (f"選號條件與通過比例只使用最新一段連續區段的 {used:,} 期；另有較早的 {len(older):,} 段"
            f"共 {sum(older):,} 期未納入：段與段之間的連續性未能確認（缺期、隔離期別或跨年邊界），"
            "不同區段不合併。各段期別見「資料健康」頁。")

GAME_NAMES = {"L": "大樂透", "P": "威力彩"}
MODE_NAMES = {"auto_relax": "自動放寬", "strict": "嚴格"}
LAYER_NAMES = {"simple": "簡單", "advanced": "進階"}
PRESET_NAMES = {"default": "原始預設", "shape": "形狀均衡", "random": "純隨機", "custom": "自訂"}
SCOPE_NAMES = {"set": "整組至少一次", "each": "每注都含"}
MANUAL_NAMES = {"include": "必選號", "exclude": "排除號",
                "include_second": "第二區必選", "exclude_second": "第二區排除"}

# id -> (name, one-line plain explanation)
CONDITIONS: dict[str, tuple[str, str]] = {
    "S01": ("上期原號／鄰號加權", "依權重調整上一期號碼與其鄰號被抽到的偏好；只改抽樣偏好，不影響中獎機率。"),
    "S02": ("奇偶比例", "限制一注裡奇數號碼的個數。"),
    "S03": ("和值範圍", "限制一注 6 個號碼加起來的總和。"),
    "S04": ("連號限制", "限制最長可以連續幾個號碼（例如 7、8、9 是 3 連號）。"),
    "S05": ("大小比例", "大於分界值算大號，限制一注大號與小號的比例。"),
    "S06": ("冷熱號", "依出現次數排出熱號（前幾名）與冷號（後幾名），再限制每注各選幾個。需要歷史資料。"),
    "S07": ("遺漏期數", "限制一注裡「很久沒開出」的號碼個數。需要歷史資料。"),
    "S08": ("AC 複雜度", "限制號碼兩兩差值的多樣程度，數值越大代表間隔越不規則。"),
    "S09": ("同尾數", "限制個位數相同的號碼最多幾個（例如 3、13、23）。"),
    "S10": ("區段分布", "依 1–10、11–20……分段，限制單段最多幾個、至少要分散到幾段。"),
    "S11": ("號碼跨度", "限制最大號碼減最小號碼的差距。"),
    "S12": ("相鄰間距", "限制由小到大相鄰兩號之間的最小與最大差距。"),
    "S13": ("歷史共現", "排除在最近幾期裡太常一起開出的號碼配對。需要歷史資料。"),
    "S14": ("上期重號", "限制與上一期重複的號碼個數。需要上期號碼。"),
}

NEEDS_HISTORY = ("S06", "S07", "S13")
NEEDS_PREVIOUS = ("S01", "S14")

PARAM_NAMES: dict[tuple[str, str], str] = {
    ("S01", "r"): "鄰號距離",
    ("S01", "beta"): "鄰號權重（0 等於不加權）",
    ("S01", "beta_prev"): "原號權重（0 等於不加權）",
    ("S02", "range"): "奇數個數",
    ("S03", "range"): "總和範圍",
    ("S04", "c"): "最長連號數",
    ("S05", "tau"): "大小分界值（大於此值算大號）",
    ("S05", "big"): "允許的大：小比例",
    ("S06", "W"): "統計週期",
    ("S06", "hot_n"): "熱號取前幾名",
    ("S06", "cold_n"): "冷號取後幾名",
    ("S06", "hot_range"): "每注熱號個數",
    ("S06", "cold_range"): "每注冷號個數",
    ("S07", "theta"): "幾期以上未開出算遺漏",
    ("S07", "range"): "遺漏號個數",
    ("S08", "range"): "AC 值範圍",
    ("S09", "M"): "同尾數最多幾個",
    ("S10", "u"): "單一區段最多幾個",
    ("S10", "v"): "至少分散幾個區段",
    ("S11", "range"): "跨度範圍",
    ("S12", "p"): "相鄰最小間距",
    ("S12", "q"): "相鄰最大間距",
    ("S13", "W"): "統計期數",
    ("S13", "cmax"): "配對共現次數上限",
    ("S14", "range"): "重號個數",
}

# S06 / extra statistics window: preset periods; 0 = full history, CUSTOM = typed by the user
CUSTOM_WINDOW = -1
WINDOW_CHOICES = (20, 50, 100, 500, 0, CUSTOM_WINDOW)


def window_name(value: int) -> str:
    return {0: "完整歷史", CUSTOM_WINDOW: "自訂"}.get(value, f"{value} 期")


def condition_label(cid: str) -> str:
    return f"{cid} {CONDITIONS[cid][0]}" if cid in CONDITIONS else cid


def ratio_name(big: int) -> str:
    """大：小 for a ticket with `big` big numbers out of six."""
    return f"{big}:{6 - big}"


def format_param(cid: str, key: str, value: Any) -> str:
    if key == "big":
        return "、".join(ratio_name(x) for x in value)
    if cid == "S06" and key == "W":
        return window_name(value)
    if isinstance(value, (list, tuple)):
        return f"{value[0]}～{value[1]}"
    return f"{value:g}" if isinstance(value, float) else str(value)


def format_condition(cid: str, condition: Mapping[str, Any]) -> str:
    """Readable form of a Condition.to_dict() mapping."""
    if not condition["enabled"]:
        return "停用"
    return "；".join(f"{PARAM_NAMES.get((cid, key), key)} {format_param(cid, key, value)}"
                    for key, value in condition["params"].items())
