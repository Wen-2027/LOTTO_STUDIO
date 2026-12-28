"""排除規則序貫檢定的跨工作階段接續（T-93；ARCHITECTURE 6.3、6.9）。只描述歷史：不改選號、
不啟用任何排除，也不改變任何一注的中獎機率。

統計量
    第 t 期規則排除 k_t 個號碼（集合 E_t 只由 t 之前的開獎決定），其中 h_t 個被開出。
    H0（N 取 6 均勻隨機、與過去獨立）下  P(h_t=j | 過去) = C(k_t,j) C(N-k_t,6-j) / C(N,6)。
    對立假設「排除號較少開出」取 Fisher 非中心超幾何（勝算比 theta<1），單期概似比
        L_t(theta) = theta^h_t C(N,6) / Z(theta,k_t)，
        Z(theta,k) = sum_i C(k,i) C(N-k,6-i) theta^i，      E0[L_t | 過去] = Z/Z = 1。
    M_T(theta) = prod_{t<=T} L_t(theta)，M_T = 三個 theta 的平均。
    保存的量（T 期之後）：
        S_T(theta) = log M_T(theta) = sum_{t<=T} log L_t(theta)
        P_T = max(0, max_{t<=T} log M_T 於各 t)          峰值（評「證據成立」）
        W_T = max(0, max_{t<=T} -S_t(0.8))               反向乘積峰值（評「已淘汰」）
        整數：觸發期數、sum h、sum k、h=0 的觸發期數、sum C(N-k_t,6)（保留基準的分子）

為何分段累加等於一次算完（對任意切點 s < T）
    S_T = S_s + sum_{s<t<=T} log L_t：以 S_s 為起值由左至右逐項相加（numpy cumsum），浮點
    加法的次序與一次算完完全相同，所以逐位元相同，不只是近似。
    P_T = max(P_s, max_{s<t<=T} log M_t)，W_T 同理；整數相加為精確運算。
    第 t 期的 (h_t, k_t) 本身：任一規則最多回看 `incremental.WINDOW`（100）期（理由見
    incremental.py），因此只用「已涵蓋段末 100 期＋新期」算出的遮罩，與整段重算相同。
    區段（缺期即斷段）內才回看；跨區段只有累計值相加，與把各段 (h,k) 接起來一次算相同。
    全部以對數累加、平均用 logaddexp，不會溢位；T 期的捨入誤差約 T 個機器精度。
    「逐位元相同」限同一份程式與 numpy；不同平台的 libm 可能差最後一位（未驗）。

任意時點有效（anytime-valid）的前提
    H0 下 M_T 是起點 1 的非負鞅，Ville：P0(存在 T：M_T >= c) <= 1/c，不論看幾次、何時停、
    分幾個工作階段。前提：(1) E_t 只用 t 之前的資料（不偷看）；(2) 規則、theta、門檻在看資料
    之前登錄，改過就是新組合（6.5）；(3) 哪些期別進入序列與開獎結果無關（缺期、隔離、資料
    更正不依結果挑選）；(4) 每期只算一次、依開獎次序。資料更正或補回缺期後存檔一律拒收、
    整段重算，重算前看過的峰值不沿用。淘汰一側另依賴 Fisher 模型（6.4）。

拒收而非合併
    存檔綁定彩種、規則與參數、各已驗證區段的期數與 SHA-256、程式與 numpy 版本。已涵蓋的期別
    必須原樣是目前歷史的開頭（先前各段完全相同，最後一段只能往後加長），否則拒收；歷史期別
    或日期未嚴格遞增（重複、亂序）也拒收。沒有任何合併兩份存檔的操作。檢查碼只防損壞，不防
    蓄意改檔（APP 不持有簽章秘密，D-094）；要驗真偽只能整段重算。

存檔只含累計值，沒有期別、日期或開獎號碼。但相差一期的兩份檔可推出該期各規則的 h、k，
配合先前歷史可能反推號碼，所以目前沒有任何頁面提供下載；啟用前須依 D-081 另行判定。

成本：接續 m 個新期 O(規則數 * (100+m) * N * 窗數)；另 O(T) 雜湊已涵蓋期別。
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from math import comb
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from ..domain.games import GAMES, PICK
from ..domain.models import Draw, history_hash
from . import exclusion
from .incremental import WINDOW
from .research_state import Rejected, _checksum, _need, _number

__all__ = ["Rejected", "State", "go_on", "findings", "dump", "load"]

KIND, VERSION = "lotto-exclusion-state", 1
MAX_BYTES = 50_000
FIELDS = {"kind", "version", "game", "code", "rules", "thetas", "segments", "totals",
          "checksum"}
_SHA = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class State:
    game: str
    segments: tuple[tuple[int, str], ...]  # (periods, history_hash) of each covered segment
    totals: dict[str, dict]                # rule label -> exclusion.Tally.kept()

    @property
    def periods(self) -> int:
        return sum(length for length, _ in self.segments)


def _label(rule: exclusion.Rule) -> str:
    return f"{rule.code}({','.join(f'{x:g}' for x in rule.args)})"


def _labels(game: str) -> list[str]:
    return [_label(rule) for rule in exclusion.registered(game)]


def code_digest() -> str:
    """Changes with numpy or any source file the totals come from."""
    here = Path(__file__).resolve()
    root = here.parents[1]
    files = [*root.glob("domain/*.py"), here, here.with_name("exclusion.py"),
             here.with_name("incremental.py")]
    out = hashlib.sha256(np.__version__.encode())
    for path in sorted(files):
        out.update(path.relative_to(root).as_posix().encode() + b"\0" + path.read_bytes())
    return out.hexdigest()


def _verified(parts: Sequence[Sequence[Draw]]) -> list[tuple[Draw, ...]]:
    """The non-empty segments, refused unless periods and dates strictly increase."""
    out = [tuple(part) for part in parts if part]
    draws = [draw for part in out for draw in part]
    for before, after in zip(draws, draws[1:]):
        _need(before.period.isdigit() and after.period.isdigit()
              and int(before.period) < int(after.period) and before.date < after.date,
              "歷史期別重複或次序錯誤")
    return out


def _covered(state: State, parts: Sequence[tuple[Draw, ...]]) -> None:
    """The periods `state` counted must be, unchanged, the beginning of `parts`."""
    _need(len(state.segments) <= len(parts), "目前歷史比存檔涵蓋的少")
    for i, (length, digest) in enumerate(state.segments):
        last = i + 1 == len(state.segments)
        _need(len(parts[i]) >= length, "目前歷史比存檔涵蓋的少")
        _need((last or len(parts[i]) == length) and history_hash(parts[i][:length]) == digest,
              "歷史資料與存檔時不同（不只是在最後新增期別），需整段重算")


def go_on(game: str, parts: Sequence[Sequence[Draw]], state: State | None = None) -> State:
    """The totals over `parts` (the verified gap-free segments, oldest first, the whole
    history). Without `state` everything is counted: the full run. With it, only the periods
    after the covered ones; a state that does not match raises Rejected and is never
    partly used. Feeding the same history again adds nothing."""
    parts = _verified(parts)
    rules = exclusion.registered(game)
    if state is None:
        state = State(game, (), {})
    else:
        _need(state.game == game, "彩種不同")
        _need(list(state.totals) == _labels(game), "規則或參數不同")
        _covered(state, parts)
    tallies = {_label(rule): exclusion.Tally(state.totals.get(_label(rule))) for rule in rules}
    for i, part in enumerate(parts):
        if i + 1 < len(state.segments):
            continue
        start = state.segments[i][0] if i < len(state.segments) else 0
        if start == len(part):
            continue
        first = max(start - WINDOW, 0)
        window, new = part[first:], slice(start - first, None)
        seen = exclusion.appearances(game, window)[new]
        for rule in rules:
            mask = exclusion.excluded(game, rule, window)[new]
            tallies[_label(rule)].add(game, *exclusion.outcome(mask, seen))
    return State(game, tuple((len(part), history_hash(part)) for part in parts),
                 {name: tally.kept() for name, tally in tallies.items()})


def findings(state: State, threshold: float = exclusion.REGISTERED_AT
             ) -> dict[str, exclusion.Finding]:
    """What exclusion.assess says of the covered periods, per registered rule."""
    return {name: exclusion.Tally(kept).finding(state.game, threshold)
            for name, kept in state.totals.items()}


def dump(state: State) -> bytes:
    body = {"kind": KIND, "version": VERSION, "game": state.game, "code": code_digest(),
            "rules": _labels(state.game), "thetas": list(exclusion.THETAS),
            "segments": [list(segment) for segment in state.segments], "totals": state.totals}
    return json.dumps({**body, "checksum": _checksum(body)}, sort_keys=True,
                      allow_nan=False).encode()


def _record(game: str, record: Any, periods: int) -> None:
    """Totals that no sequence of periods could give are refused."""
    counts = exclusion.Tally.COUNTS
    _need(isinstance(record, dict) and set(record) == {"logs", "peak", "worst", *counts})
    logs = record["logs"]
    _need(isinstance(logs, list) and len(logs) == len(exclusion.THETAS))
    _need(all(map(_number, [*logs, record["peak"], record["worst"]])))
    _need(record["peak"] >= 0 and record["worst"] >= 0)
    _need(all(type(record[name]) is int and record[name] >= 0 for name in counts))
    triggers, drawn, excluded, retained, base = (record[name] for name in counts)
    n = GAMES[game].n
    _need(retained <= triggers <= periods)
    _need(triggers <= excluded <= n * triggers)
    hit = triggers - retained                      # triggered periods with h >= 1
    _need(hit <= drawn <= min(PICK * hit, excluded))
    _need(base <= triggers * comb(n - 1, PICK))


def load(blob: bytes, game: str, parts: Sequence[Sequence[Draw]]) -> State:
    """The state to go on from. Raises Rejected, and nothing else, for a file that is
    damaged or does not belong to this game, these rules, this code and this history."""
    _need(len(blob) <= MAX_BYTES, "檔案過大")
    try:
        stored = json.loads(blob.decode("utf-8"))
        _need(isinstance(stored, dict) and set(stored) == FIELDS)
        checksum = stored.pop("checksum")
        _need(stored["kind"] == KIND and type(stored["version"]) is int
              and stored["version"] == VERSION, "不是本版本的排除規則進度檔")
        _need(checksum == _checksum(stored), "檔案已損壞或被改動")
    except Rejected:
        raise
    except (ValueError, RecursionError):  # bad bytes, bad JSON, NaN or Infinity
        raise Rejected("無法讀取") from None
    _need(stored["game"] == game, "彩種不同")
    _need(stored["code"] == code_digest(), "計算程式已更新，需重新計算")
    _need(stored["rules"] == _labels(game) and stored["thetas"] == list(exclusion.THETAS),
          "規則或參數不同")
    segments, totals = stored["segments"], stored["totals"]
    _need(isinstance(segments, list) and all(
        isinstance(s, list) and len(s) == 2 and type(s[0]) is int and s[0] > 0
        and isinstance(s[1], str) and _SHA.fullmatch(s[1]) for s in segments))
    _need(isinstance(totals, dict) and set(totals) == set(_labels(game)))
    state = State(game, tuple((length, digest) for length, digest in segments),
                  {name: totals[name] for name in _labels(game)})  # registration order
    for record in state.totals.values():
        _record(game, record, state.periods)
    _covered(state, _verified(parts))
    return state
