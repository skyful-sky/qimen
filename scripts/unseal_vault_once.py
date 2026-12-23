"""第 5 階段單次正式入口。無調參、重試或指定其他權重的參數。"""

from pathlib import Path
import sys
from qimen_lab.vault import unseal_once

if __name__ == "__main__":
    if len(sys.argv) != 1:
        sys.exit("本程式不接受參數")
    try:
        unseal_once(Path(__file__).resolve().parents[1])
    except Exception as exc:
        reason = str(exc) if isinstance(exc, PermissionError) else type(exc).__name__
        sys.exit(f"解封中止，若已申領不得再試。{reason}")
    print("單次評分完成，摘要已寫入 reports/gate3_vault_receipt.json")
