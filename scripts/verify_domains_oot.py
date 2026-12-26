"""核對新增來源的歷史申領、預測承諾與計分，不開啟保留明文。"""

import json

from qimen_lab.expansion.receipts import verify

if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
