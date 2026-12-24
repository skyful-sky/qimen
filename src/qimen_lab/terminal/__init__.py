"""一次性確認的純推論和評分。此套件不提供解封方法。"""

import json

from ..data.splits import ROOT

PLAN = json.loads((ROOT / "configs/terminal_plan.json").read_bytes())
