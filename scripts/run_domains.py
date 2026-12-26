"""只執行已登記且有可驗證發現區的任務。"""

import argparse

from qimen_lab.expansion.execution import run

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("tasks", nargs="*", help="指定部分任務，預設依序完成全部未完成項目")
    args = p.parse_args()
    run(args.tasks or None)
