"""先計算開放區命盤，程式不接收保留檔路徑。"""

from qimen_lab.data.splits import NATAL, load
from qimen_lab.natal.moments import BASE, MODES, births
from qimen_lab.natal.native import populate


def run():
    keys = set()
    for name in NATAL:
        rows = set(births(load(name)))
        modes = MODES if name == "cura" else (BASE, "leap")
        for mode in modes:
            for row in rows:
                keys.update(row.tianji_keys(mode))
        print(name, "累積天紀盤數", len(keys), flush=True)
    populate("tianji", keys, progress=True)


if __name__ == "__main__":
    run()
