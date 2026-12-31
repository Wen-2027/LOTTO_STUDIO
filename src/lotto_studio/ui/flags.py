"""The research page's switch and name. It imports no page and no Streamlit, so that any
module may ask without pulling in the pages (T-276)."""
from __future__ import annotations

import os

RESEARCH_PAGE = "策略研究"
RESEARCH_FLAG = "LOTTO_RESEARCH"


def research_enabled() -> bool:
    return os.environ.get(RESEARCH_FLAG, "").strip() == "1"
