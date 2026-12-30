"""Read-only figure under a result: the chance that any ticket of the set wins (T-156)."""
from __future__ import annotations

from typing import Sequence

import streamlit as st

from ..backtest.union_prize import current_table, union_prize
from ..domain.models import Ticket
from .prize import presumed_note


def render(game: str, tickets: Sequence[Ticket]) -> None:
    try:
        table = current_table(game)
    except ValueError:  # the prize table no longer fits the counting: the rest still shows
        st.info("整組中獎機率暫不提供：現行獎級規則與本頁的計算方式不符。選號結果不受影響。")
        return
    numbers = [(t.main, t.second) for t in tickets]
    whole, one = union_prize(game, numbers), union_prize(game, numbers[:1])
    with st.expander("整組中獎機率（精確計算）"):
        with st.grid(2, min_column_width=150, gap="xsmall"):
            st.metric(f"這 {len(numbers)} 注至少一注中獎", f"{whole.share:.2%}")
            st.metric("單注中獎（每一注都相同）", f"{one.share:.2%}")
        st.caption("指同一期開獎時，這組號碼中至少有一注中任一獎項（含最低獎項）的機率；不是頭獎機率，"
                   "不含獎金金額。假設開獎均勻隨機，逐一計入全部開獎結果，不是抽樣模擬。")
        st.caption("單注中獎機率沒有改變。整組數字較高只是因為注數較多、要付的注金也較多，"
                   "不代表每一注或每一元的中獎機會提高。各注號碼重疊時，整組數字會低於各注機率相加。")
        st.caption(f"獎級依版本日期 {table.issued_on}、最後核對日 {table.verified_on} 的規則；"
                   f"之後若公告變更，以公告為準。{presumed_note(game, [table.first_period])}")
