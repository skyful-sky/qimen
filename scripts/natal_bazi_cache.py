"""建立四柱規則的匿名排盤快取，僅限發現區。"""

from qimen_lab.data.splits import NATAL, load
from qimen_lab.natal.almanac import mingyu_keys
from qimen_lab.natal.moments import BASE, MODES, births
from qimen_lab.natal.native import populate


def run():
    keys = set()
    for name in NATAL:
        rows = set(births(load(name)))
        modes = MODES[:-1] if name == "cura" else (BASE,)
        for mode in modes:
            for row in rows:
                keys.update(mingyu_keys(row, mode))
        print(name, "累積四柱鍵", len(keys), flush=True)
    populate("mingyu", keys, progress=True)


if __name__ == "__main__":
    run()
