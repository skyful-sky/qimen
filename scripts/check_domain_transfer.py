"""開放區條件終點映射與非競賽推論驗證。"""

import argparse

from qimen_lab.expansion.coverage import audit

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--schema-only", action="store_true", help="只核對欄位語義與資格")
    audit(numeric=not p.parse_args().schema_only)
