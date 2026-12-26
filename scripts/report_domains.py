"""按預案校正全部已申領的公開資料驗證。結案只准執行一次。"""

import argparse
import json

from qimen_lab.expansion.analysis import close, publish

if __name__ == "__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--close", action="store_true", help="驗證已發布結果後追加結案")
    if cmd.parse_args().close:
        print("本次追加結案", close())
    else:
        stats = publish()
        print(
            json.dumps(
                {k: v for k, v in stats.items() if k != "tasks"},
                ensure_ascii=False,
                indent=2,
            )
        )
