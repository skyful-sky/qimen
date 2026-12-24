"""僅確認已提交並推送配置的開放區時外段。永不接受任意資料路徑。"""

import argparse

from qimen_lab.research.confirmation import confirm
from qimen_lab.research.custody import STAGES, OpenConfirmation

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=STAGES)
    args = p.parse_args()
    arm = OpenConfirmation(args.stage)
    for name in STAGES[args.stage][1]:
        confirm(name, arm)
