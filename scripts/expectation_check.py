"""以本機真實資料核對「歷史統計」頁分開標示的兩個遺漏期望值（T-126、T-144）。

    .venv\\Scripts\\python -I -B scripts\\expectation_check.py --data-dir DIR

請用 deploy/acceptance.md 的 .venv。DIR 是 scripts/data_cli.py 的 --data-dir，只讀不寫、不連網。
每個彩種、每個固定的統計週期各以 Streamlit 的介面測試工具執行一次頁面（開啟 S07／S09
指標），取出畫面上的「單號期望」與「合併值」，各與這裡逐項直接加總算出的值比對，並核對
畫面寫的期數。逐號的實際「平均」不在此比對（由 indicator_check.py 重算）；自訂起訖區間
沒有執行。

只印彩種、週期、期數、理論值與通過與否；不含期別、日期或號碼，例外只印類別名稱。
結束碼：0 全部相符；1 有不符；2 無法執行；3 任一彩種沒有資料（未全部核對）；4 中斷。
"""
from __future__ import annotations

import argparse
import math
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.append(str(ROOT / "scripts"))  # -I does not add it

from streamlit import config  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from indicator_check import verdict  # noqa: E402

from lotto_studio.domain.games import GAMES, PICK  # noqa: E402
from lotto_studio.ui import local_data  # noqa: E402
from lotto_studio.ui.texts import CUSTOM_WINDOW, WINDOW_CHOICES, window_name  # noqa: E402

# the page's own sentence: period count, then each figure under its own name
SHOWN = re.compile(r"([0-9,]+) 期時有兩個算法不同的理論期望.*?"
                   r"單號期望（該號有完成的遺漏時）約 ([0-9.]+) 期.*?"
                   r"合併值（期望總長度÷期望個數）約 ([0-9.]+) 期")


def direct(game: str, periods: int) -> tuple[float, float]:
    """(one number's own mean of completed gaps given it has one, mean of all numbers' gaps
    pooled) over ``periods`` >= 2 periods, summed term by term apart from the product."""
    p = PICK / GAMES[game].n
    q = 1 - p
    chance = [math.exp(math.lgamma(periods + 1) - math.lgamma(k + 1) - math.lgamma(periods - k + 1)
                       + k * math.log(p) + (periods - k) * math.log(q))
              for k in range(periods + 1)]
    some = range(2, periods + 1)  # k appearances leave k - 1 gaps, (periods - k)/(k + 1) each
    each = (math.fsum(chance[k] * (periods - k) / (k + 1) for k in some)
            / math.fsum(chance[k] for k in some))
    places = [(periods - 1 - gap) * q ** gap for gap in range(periods - 1)]
    return each, math.fsum(gap * w for gap, w in enumerate(places)) / math.fsum(places)


def captions(game: str, choice: int) -> list[str]:
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=900)
    for key, value in (("w_page", "歷史統計"), ("w_stats_game", game),
                       ("w_stats_window", choice), ("w_stats_indicators", True)):
        app.session_state[key] = value
    app.run()
    if app.exception:
        raise RuntimeError("page")
    return [c.value for c in app.caption]


def agrees(shown: list[str], periods: int, each: float, pooled: float) -> bool:
    found = [match for match in map(SHOWN.search, shown) if match]
    return (len(found) == 1 and int(found[0][1].replace(",", "")) == periods
            and all(abs(float(said) - value) <= 0.005 + 1e-9  # two decimals on the page
                    for said, value in zip(found[0].groups()[1:], (each, pooled))))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="核對歷史統計頁的兩個遺漏期望值。")
    parser.add_argument("--data-dir", type=Path, required=True,
                        help="data_cli.py 的資料目錄（只讀）")
    args = parser.parse_args(argv)
    root = args.data_dir.resolve()
    good, game, without = True, "", []
    before = os.environ.get(local_data.ENV_VAR), config.get_option("server.address")
    try:
        os.environ[local_data.ENV_VAR] = str(root)
        config.set_option("server.address", "localhost")  # AppTest serves no one
        for game in GAMES:
            path = root / "observations" / f"draws_{game}.csv"
            if not path.is_file():
                print(f"{game}: 沒有資料檔", flush=True)
                without.append(game)
                continue
            data = None
            if len(path.read_bytes().splitlines()) > 1:  # a header alone is no data
                if local_data.remote():  # the page would not read the local files
                    print(f"{game}: 無法核對（已設定部署或遠端資料來源）", flush=True)
                    return 2
                data = local_data.load(str(root), game)
                if data.problem and "沒有已驗證的連續區段" not in data.problem:
                    print(f"{game}: 無法核對（資料無法載入）", flush=True)
                    return 2
            if data is None or len(data.draws) < 2:
                print(f"{game}: 沒有已驗證的連續區段（至少 2 期）", flush=True)
                without.append(game)
                continue
            for choice in (c for c in WINDOW_CHOICES if c != CUSTOM_WINDOW):
                periods = len(data.draws[-choice:])  # 0 keeps everything
                each, pooled = direct(game, periods)
                ok = agrees(captions(game, choice), periods, each, pooled)
                good = good and ok
                print(f"{game} 遺漏期望值（{window_name(choice)}）: {'PASS' if ok else 'FAIL'}"
                      f"  期數={periods}  單號期望={each:.2f}  合併值={pooled:.2f}", flush=True)
    except KeyboardInterrupt:
        print("中斷：未完成，不是通過", flush=True)
        return 4
    except Exception as exc:  # a message or a traceback could quote a row: the kind only
        print(f"{game}: 無法核對（{type(exc).__name__}）", flush=True)
        return 2
    finally:
        if before[0] is None:
            os.environ.pop(local_data.ENV_VAR, None)
        else:
            os.environ[local_data.ENV_VAR] = before[0]
        config.set_option("server.address", before[1])
    if len(without) == len(GAMES):
        return 3
    line, code = verdict(good, without)
    print(line, flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
