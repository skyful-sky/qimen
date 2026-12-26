"""枚舉事前日格，與任何一筆真實結果無關。"""

from qimen_lab.data.common import ROOT, stable_bytes, store
from qimen_lab.expansion.fetch import YEARS
from qimen_lab.natal.domain_clock import annual_bank, signature
from qimen_lab.vault import ensure

if __name__ == "__main__":
    hashes = {}
    for year in YEARS:
        _, chart, h = annual_bank(year, save=True)
        hashes[year] = h
        print(year, len(chart) * 24, "盤", flush=True)
    lock = ROOT / "configs/domain_clock.lock.json"
    data = stable_bytes(dict(signature=signature(), hashes=hashes)) + b"\n"
    if lock.exists():
        ensure(data == lock.read_bytes(), "排盤重建失敗")
    else:
        store(lock, data)
