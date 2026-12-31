"""在擁有者電腦上，用本機真實開獎資料做全歷史走步回測（T-102）。分批、可接續、只印彙總。

    .venv\\Scripts\\python -I -B scripts\\backtest_full.py --data-dir DIR --state FILE
    .venv\\Scripts\\python -I -B scripts\\backtest_full.py --data-dir DIR --self-check 30

請用 deploy/acceptance.md 的 .venv。DIR 是 scripts/data_cli.py 的 --data-dir，只讀不寫，
不連網。走步、引擎、隨機對照與精確基準都是「策略回測」頁用的同一套程式：每期只讀同一
區段裡該期之前的資料。兩彩種的每個已驗證連續區段都分開走步（歷史不跨區段串接），各期
結果再依彩種加總。只用年度檔匯入的觀測表，不含每日結果頁的列。

進度檔（--state）只存彙總計數與雜湊，沒有期別、日期、號碼或逐期結果，每批用替換檔案
的方式寫入。重新執行同一指令即接續。進度檔損壞、被改動，或與目前的資料、設定、程式不符
時一律拒絕，不會自行從頭算；要重算請改用另一個 --state 檔名。執行期間請勿更新資料。

全部判定完才印命中與檢定（避免看到中途結果才決定何時停）。引擎每期約需數秒，全歷史
可能要數小時以上。回測只用來檢查實作，不是預測能力的證明。

結束碼：0 完成（或自我核對一致）；1 自我核對不一致；2 無法執行或拒絕接續；3 沒有資料，或
自我核對時任一彩種沒有資料（未全部核對）；
4 尚未完成（時間到或 Ctrl+C，以同一指令再執行），或自我核對因引擎達時間上限而無法判定。
進度檔所在資料夾會多一個 .lock 檔；同一資料夾同時只能跑一個。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))  # -I does not add it

from research_check import game_data, ticker  # noqa: E402  (same reading of the data)

from lotto_studio.backtest import (EngineStrategy, baseline, cell_pmf,  # noqa: E402
                                   random_strategy, resumable, walk_forward)
from lotto_studio.data.lock import LockTimeout, data_lock  # noqa: E402
from lotto_studio.data.store import write_atomic  # noqa: E402
from lotto_studio.domain.games import GAMES, PICK  # noqa: E402
from lotto_studio.domain.models import Draw, history_hash  # noqa: E402
from lotto_studio.domain.prizes import TABLES  # noqa: E402
from lotto_studio.ui.limits import DEFAULT_TICKETS, ticket_cap  # noqa: E402
from lotto_studio.ui.texts import corroborated_notice  # noqa: E402  (the pages' wording)

FORMAT = "lotto-backtest-full/1"
MAX_BYTES = 1_000_000
ALPHA = 0.05
STRATEGIES = {"engine": "本工具引擎", "random": "隨機選號（對照）"}
TALLY_FIELDS = {"groups", "hits", "extra_hits", "tiers", "statuses", "time_limited",
                "refine_limited"}


class Refused(Exception):
    """固定文字，可直接顯示：不含路徑以外的任何檔案內容。"""


@dataclass(frozen=True)
class Tally:
    """一個彩種已判定期間的彙總；不含期別、日期或號碼。

    各期獨立，隨機基準的分布只取決於（注數、獎級表、有無特別號）各有幾期，所以這些
    計數加上實際總數就足以做與逐期資料相同的檢定。"""
    groups: dict[tuple[int, str | None, bool], int] = field(default_factory=dict)
    hits: tuple[int, ...] = (0,) * (PICK + 1)   # 命中 0..6 的注期數
    extra_hits: int = 0
    tiers: dict[tuple[str, str], int] = field(default_factory=dict)
    statuses: dict[str, int] = field(default_factory=dict)  # 引擎各期狀態
    time_limited: int = 0
    refine_limited: int = 0

    @property
    def done(self) -> int:
        return sum(self.groups.values())

    @property
    def tickets(self) -> int:
        return sum(key[0] * count for key, count in self.groups.items())

    def plus(self, part, statuses: Mapping[str, int]) -> Tally:
        """加上一段 walk_forward 的結果；回傳新物件，原物件不變（中斷時不會只加一半）。"""
        groups = Counter(self.groups)
        for (m, table, has_extra), count in baseline.period_groups(part).items():
            groups[m, None if table is None else table.first_period, has_extra] += count
        tiers = dict(self.tiers)
        for key, count in part.tier_counts().items():
            tiers[key] = tiers.get(key, 0) + count
        return Tally(
            dict(groups), tuple(a + b for a, b in zip(self.hits, part.hit_counts())),
            self.extra_hits + part.total_extra_hits, tiers,
            dict(Counter(self.statuses) + Counter(statuses)),
            self.time_limited + len(part.time_limited_periods),
            self.refine_limited + len(part.refine_limited_periods))

    def to_json(self) -> dict:
        return {"groups": [[*key, count] for key, count in self.groups.items()],
                "hits": list(self.hits), "extra_hits": self.extra_hits,
                "tiers": [[*key, count] for key, count in self.tiers.items()],
                "statuses": self.statuses, "time_limited": self.time_limited,
                "refine_limited": self.refine_limited}


def _need(holds: bool, why: str = "進度檔內容不符格式") -> None:
    if not holds:
        raise Refused(why)


def _count(value: object) -> bool:
    return type(value) is int and value >= 0


def _tables(game: str) -> dict:
    return {t.first_period: t for t in TABLES if t.game == game}


def _groups_from(tables: dict, m: int, rows: object) -> dict:
    """進度檔的（注數、獎級表、有無特別號）期數。"""
    groups = {}
    for size, table, has_extra, count in rows:
        _need(_count(size) and size <= m and (table is None or table in tables)
              and type(has_extra) is bool and _count(count) and count > 0
              and (size, table, has_extra) not in groups)
        groups[size, table, has_extra] = count
    return groups


def _tiers_from(tables: dict, groups: dict, rows: object) -> dict:
    """進度檔的各獎級中獎數；不得多於該獎級表可比對的注期數。"""
    tiers = {}
    for first, name, count in rows:
        _need(first in tables and name in [t.name for t in tables[first].tiers]
              and _count(count) and (first, name) not in tiers
              and count <= sum(k[0] * n for k, n in groups.items() if k[1:] == (first, True))
              and any(k[1:] == (first, True) for k in groups))
        tiers[first, name] = count
    return tiers


def _check_totals(out: Tally, groups: dict, strategy: str, total: int, hits: object,
                  statuses: object) -> None:
    """各項總數彼此一致。"""
    _need(isinstance(hits, list) and len(hits) == PICK + 1 and all(map(_count, hits))
          and sum(hits) == out.tickets and out.done <= total
          and _count(out.extra_hits)
          and out.extra_hits <= sum(k[0] * n for k, n in groups.items() if k[2])
          and isinstance(statuses, dict) and all(map(_count, statuses.values()))
          and sum(statuses.values()) == (out.done if strategy == "engine" else 0)
          and _count(out.time_limited) and out.time_limited <= out.done
          and _count(out.refine_limited) and out.refine_limited <= out.done)


def tally_from(game: str, m: int, strategy: str, total: int, stored: object) -> Tally:
    """由進度檔還原並核對彼此一致；任何不符都拒絕。"""
    _need(isinstance(stored, dict) and set(stored) == TALLY_FIELDS)
    tables = _tables(game)
    groups = _groups_from(tables, m, stored["groups"])
    tiers = _tiers_from(tables, groups, stored["tiers"])
    hits, statuses = stored["hits"], stored["statuses"]
    out = Tally(groups, tuple(hits), stored["extra_hits"], tiers, statuses,
                stored["time_limited"], stored["refine_limited"])
    _check_totals(out, groups, strategy, total, hits, statuses)
    return out


def code_id() -> str:
    """引擎、走步、numpy、基準或本工具任一改變就不同。"""
    out = hashlib.sha256(resumable.code_version().encode())
    for path in (Path(baseline.__file__), Path(__file__)):
        out.update(path.read_bytes())
    return out.hexdigest()


def identity(strategy: str, m: int, seed: int, warmup: int,
             parts: Mapping[str, list[list[Draw]]]) -> dict:
    return {"code": code_id(), "strategy": strategy, "m": m, "seed": seed, "warmup": warmup,
            "history": {game: [history_hash(part) for part in found]
                        for game, found in parts.items()}}


def places(parts: list[list[Draw]], warmup: int) -> list[tuple[int, int]]:
    """依序要判定的（區段, 區段內位置）；每段略過最前面 warmup 期。"""
    return [(i, t) for i, part in enumerate(parts) for t in range(warmup, len(part))]


def _checksum(body: dict) -> str:
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(text.encode()).hexdigest()


def save_state(path: Path, ident: dict, tallies: Mapping[str, Tally]) -> None:
    body = {"format": FORMAT, "identity": ident,
            "games": {game: tally.to_json() for game, tally in tallies.items()}}
    write_atomic(path, json.dumps({**body, "checksum": _checksum(body)},
                                  ensure_ascii=False).encode("utf-8"))


def load_state(path: Path, ident: dict, totals: Mapping[str, int]) -> dict[str, Tally]:
    """沒有檔案才從零開始；檔案存在但不能用一律 Refused，且不改動它。"""
    if not path.exists():
        return {game: Tally() for game in totals}
    _need(path.is_file(), "--state 指到的不是檔案")
    _need(path.stat().st_size <= MAX_BYTES, "進度檔過大，不是本工具寫的檔案")
    try:
        stored = json.loads(path.read_bytes().decode("utf-8"))
        checksum = stored.pop("checksum")
        _need(stored["format"] == FORMAT, "不是本版本的回測進度檔")
        _need(checksum == _checksum(stored), "進度檔已損壞或被改動")
        _need(set(stored) == {"format", "identity", "games"})
        found = stored["identity"]
        _need(isinstance(found, dict) and set(found) == set(ident))
        names = {"code": "計算程式", "strategy": "策略", "m": "注數", "seed": "種子",
                 "warmup": "暖身期數", "history": "歷史資料"}
        other = [name for key, name in names.items() if found[key] != ident[key]]
        _need(not other, f"進度檔與本次不符（{'、'.join(other)}）")
        _need(set(stored["games"]) == set(totals))
        return {game: tally_from(game, ident["m"], ident["strategy"], total,
                                 stored["games"][game]) for game, total in totals.items()}
    except Refused:
        raise
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise Refused("進度檔無法讀取（損壞或不是本工具的檔案）") from None


Judge = Callable[[str, int, int, Tally], Tally]


def advance(path: Path, ident: dict, tallies: dict[str, Tally],
            todo: Mapping[str, list[tuple[int, int]]], judge: Judge, batch: int,
            minutes: float | None) -> None:
    """逐期判定到完成、時間到或 Ctrl+C；每 batch 期及結束時寫進度檔。"""
    started, new, saved = time.monotonic(), 0, dict(tallies)
    try:
        for game, where in todo.items():
            first = tallies[game].done
            tick = ticker(f"{game} 本次", len(where) - first)
            while (at := tallies[game].done) < len(where):
                if minutes is not None and time.monotonic() - started >= minutes * 60:
                    return
                tallies[game] = judge(game, *where[at], tallies[game])
                new += 1
                if new % batch == 0:
                    save_state(path, ident, tallies)
                    saved = dict(tallies)
                tick(at + 1 - first)
    except KeyboardInterrupt:  # 進行中的那一期捨棄，已完成的在下面寫入
        print("已中斷。", file=sys.stderr, flush=True)
    finally:
        if tallies != saved:
            save_state(path, ident, tallies)


def settings(game: str, m: int, seed: int) -> dict:
    """與「策略回測」頁的預設條件相同。"""
    out = {"game": game, "m": m, "mode": "auto_relax", "h4_disjoint": True, "seed": seed}
    if GAMES[game].second_n:
        out["h6_second_disjoint"] = True
    return out


def make_strategy(name: str, game: str, m: int, seed: int):
    if name == "engine":
        return EngineStrategy(settings(game, m, seed))
    return random_strategy(game, m, seed)


def judge_one(game: str, part: list[Draw], t: int, strategy, tally: Tally) -> Tally:
    before = Counter(getattr(strategy, "statuses", {}))
    result = walk_forward(game, part, strategy, warmup=t, stop=t + 1)
    return tally.plus(result, Counter(getattr(strategy, "statuses", {})) - before)


def assess(game: str, tally: Tally, configurations: int) -> list:
    """由彙總做精確基準與檢定（backtest.baseline）。"""
    tables = _tables(game)
    groups = Counter({(m, None if first is None else tables[first], has): count
                      for (m, first, has), count in tally.groups.items()})
    found = baseline.grouped_baseline(game, groups, tally.tiers)
    total = sum(x * count for x, count in enumerate(tally.hits))
    return baseline.grouped_checks(game, total, tally.extra_hits, tally.tiers, groups, found,
                                   alpha=ALPHA, configurations=configurations)


def check_name(game: str, name: str) -> str:
    if name == "first-zone hits":
        return "第一區總命中數"
    if name == "special or second hits":
        return "選中特別號的注期數" if game == "L" else "第二區命中的注期數"
    return name.replace(" (table from ", "（規則表起始期別 ").replace(")", "）")


def report(game: str, tally: Tally, hashes: list[str], joined: Sequence[Sequence[int]],
           strategy: str, configurations: int) -> None:
    by = lambda keep: sum(count for key, count in tally.groups.items() if keep(key))  # noqa: E731
    print(f"[{game}] 判定 {tally.done:,} 期、{tally.tickets:,} 注期、{len(hashes)} 個區段")
    print(f"[{game}] 沒有號碼 {by(lambda k: not k[0]):,} 期；獎級規則未核實 "
          f"{by(lambda k: k[1] is None):,} 期；缺特別號／第二區 {by(lambda k: not k[2]):,} 期")
    for number, (digest, years) in enumerate(zip(hashes, joined), 1):
        print(f"[{game}] 區段 {number} history_hash {digest}")
        if years:
            print(corroborated_notice(f"[{game}] 區段 {number} ", years))
    if strategy == "engine":
        print(f"[{game}] 引擎各期狀態：" + "、".join(
            f"{k} {v} 期" for k, v in sorted(tally.statuses.items())))
        print(f"[{game}] 引擎達時間上限 {tally.time_limited} 期、放寬精修達上限 "
              f"{tally.refine_limited} 期（這些期不保證可重現）")
    if not tally.tickets:
        print(f"[{game}] 沒有任何號碼，無法比較。")
        return
    chance = cell_pmf(game).sum(axis=1)
    for x, count in enumerate(tally.hits):
        print(f"[{game}] 第一區命中 {x}：實際 {count:,}，隨機期望 {tally.tickets * chance[x]:.2f}")
    checks = assess(game, tally, configurations)
    print(f"[{game}] 與隨機票券精確基準對照：顯著水準 {ALPHA} 除以 "
          f"{len(checks) * configurations}（{len(checks)} 項檢定 x {configurations} 組設定）")
    for c in checks:
        method = "二項精確" if c.method == "binomial" else "組合精確"
        print(f"[{game}] {check_name(game, c.name)}：實際 {c.observed:,}，隨機期望 "
              f"{c.expected:.2f}，p={c.p_value:.4f}（{method}），超出隨機範圍："
              f"{'是' if c.significant else '否'}")


def self_check(strategy: str, m: int, seed: int, parts: Mapping[str, list[list[Draw]]],
               periods: int) -> int:
    """最長區段的前 periods 期：一次走完，與逐期累加（中途存檔再讀回）必須相同。"""
    worst = 0
    for game, found in parts.items():
        part = max(found, key=len)
        stop = min(periods, len(part))
        one = walk_forward(game, part, make_strategy(strategy, game, m, seed), warmup=0,
                           stop=stop)
        again, tally = make_strategy(strategy, game, m, seed), Tally()
        for t in range(stop):
            tally = judge_one(game, part, t, again, tally)
            if t == stop // 2:
                stored = json.loads(json.dumps(tally.to_json(), ensure_ascii=False))
                tally = tally_from(game, m, strategy, stop, stored)
        expected = baseline.compare(one, baseline.exact_baseline(one), alpha=ALPHA)
        same = (tally.done == stop and list(tally.hits) == one.hit_counts()
                and tally.extra_hits == one.total_extra_hits and tally.tiers == one.tier_counts()
                and (not tally.tickets or assess(game, tally, 1) == expected))
        limited = tally.time_limited or one.time_limited_periods
        word = "一致" if same else "無法判定（有期達時間上限，不可重現）" if limited else "不一致"
        print(f"{game} 自我核對（{stop} 期）：{word}", flush=True)
        worst = max(worst, 0 if same else 4 if limited else 1)
    return worst


def self_check_end(worst: int, without: Sequence[str]) -> tuple[str, int]:
    """自我核對的結語（兩彩種都有資料時為空字串）與結束碼；缺彩種不算通過（T-145）。"""
    if not without:
        return "", worst
    found = {0: "已核對的部分一致", 1: "有不符"}.get(worst, "有無法判定的部分")
    return f"總結：{found}，但未全部核對（{'、'.join(without)} 沒有資料）", worst or 3


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="全歷史走步回測：分批、可接續、只印彙總。詳細說明見本檔開頭。",
        epilog="結束碼：0 完成；1 自我核對不一致；2 無法執行或拒絕接續；3 沒有資料（自我核對時任一"
               "彩種沒有資料亦同）；4 尚未完成。")
    parser.add_argument("--data-dir", type=Path, required=True,
                        help="data_cli.py 的資料目錄（只讀）")
    parser.add_argument("--state", type=Path,
                        help="進度檔（只含彙總）；須在資料目錄與程式資料夾之外")
    parser.add_argument("--strategy", choices=STRATEGIES, default="engine",
                        help="engine：引擎（預設條件）；random：隨機對照")
    parser.add_argument("--m", type=int, default=DEFAULT_TICKETS,
                        help=f"每期注數（預設 {DEFAULT_TICKETS}）")
    parser.add_argument("--seed", type=int, default=1, help="亂數種子（預設 1）")
    parser.add_argument("--warmup", type=int, default=0,
                        help="每個區段最前面不判定、只當歷史的期數（預設 0）")
    parser.add_argument("--batch", type=int, default=10, help="每判定幾期寫一次進度檔（預設 10）")
    parser.add_argument("--minutes", type=float, help="超過此分鐘數就不再開始下一期")
    parser.add_argument("--compared", type=int,
                        help="含本次，你總共比較過幾組設定（兩彩種算兩組；預設為本次彩種數）")
    parser.add_argument("--self-check", type=int, metavar="期數",
                        help="不寫進度檔，只核對分批累加與一次走完是否相同")
    args = parser.parse_args(argv)
    caps = [ticket_cap(spec, True, True) for spec in GAMES.values()]
    if not 1 <= args.m <= min(caps):
        parser.error(f"--m 須為 1 到 {min(caps)}")
    if not 0 <= args.seed < 2 ** 32 or args.warmup < 0 or args.batch < 1:
        parser.error("--seed 須為 0 到 4294967295，--warmup 不可為負，--batch 至少 1")
    if args.minutes is not None and not args.minutes >= 0:
        parser.error("--minutes 不可為負")
    if args.compared is not None and args.compared < 1:
        parser.error("--compared 至少 1")
    if args.self_check is None and args.state is None:
        parser.error("需要 --state（或改用 --self-check）")
    if args.self_check is not None and args.self_check < 1:
        parser.error("--self-check 至少 1")
    return args


def run(args: argparse.Namespace) -> int:
    state = None if args.state is None else args.state.resolve()
    if state is not None:
        for folder in (ROOT, args.data_dir.resolve()):
            _need(not state.is_relative_to(folder), "--state 須放在資料目錄與程式資料夾之外")
    parts: dict[str, list[list[Draw]]] = {}
    joined: dict[str, list[list[int]]] = {}
    for game in GAMES:
        # 同一份快照只讀、只解析一次：區段與各區段的佐證接合年度
        found, years = game_data(args.data_dir, game)
        if found:
            parts[game], joined[game] = found, years
        else:
            print(f"{game}: 沒有資料檔或已驗證的連續區段", flush=True)
    todo = {game: places(found, args.warmup) for game, found in parts.items()}
    if not any(todo.values()):
        print("沒有可判定的期別。")
        return 3
    if args.self_check is not None:
        worst = self_check(args.strategy, args.m, args.seed, parts, args.self_check)
        line, code = self_check_end(worst, [game for game in GAMES if game not in parts])
        if line:
            print(line, flush=True)
        return code
    ident = identity(args.strategy, args.m, args.seed, args.warmup, parts)
    totals = {game: len(where) for game, where in todo.items()}
    made: dict[str, object] = {}

    def judge(game: str, i: int, t: int, tally: Tally) -> Tally:
        if game not in made:
            made[game] = make_strategy(args.strategy, game, args.m, args.seed)
        return judge_one(game, parts[game][i], t, made[game], tally)

    with data_lock(state.parent, timeout=0):
        tallies = load_state(state, ident, totals)
        done, total = sum(t.done for t in tallies.values()), sum(totals.values())
        print(f"{'接續進度檔' if state.exists() else '新的進度檔'}：已完成 {done:,}／{total:,} 期",
              file=sys.stderr, flush=True)
        advance(state, ident, tallies, todo, judge, args.batch, args.minutes)
    done = sum(t.done for t in tallies.values())
    if done < total:
        for game, tally in tallies.items():
            print(f"[{game}] 已完成 {tally.done:,}／{totals[game]:,} 期")
        print("尚未完成，不顯示命中與檢定。以同一指令再執行會接續。")
        return 4
    configurations = args.compared or len(parts)
    print(f"策略：{STRATEGIES[args.strategy]}；每期 {args.m} 注；種子 {args.seed}；"
          f"每段暖身 {args.warmup} 期")
    for game, tally in tallies.items():
        report(game, tally, ident["history"][game], joined[game], args.strategy, configurations)
    print("回測只用來檢查實作，不是預測能力的證明；「超出隨機範圍：是」表示應檢查實作或資料。")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse(argv)
    try:
        return run(args)
    except Refused as exc:
        print(f"拒絕執行：{exc}。要重算請改用另一個 --state 檔名。")
    except LockTimeout:
        print("拒絕執行：另一個程序正在使用進度檔所在的資料夾。")
    except KeyboardInterrupt:
        print("已中斷，尚未完成。以同一指令再執行會接續。")
        return 4
    except Exception as exc:  # a message or a traceback could quote a row: the kind only
        print(f"無法執行（{type(exc).__name__}）")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
