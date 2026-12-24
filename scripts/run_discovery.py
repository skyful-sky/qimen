"""先完成登記並核對發現區矩陣後執行。"""

import argparse

from qimen_lab.data.splits import NAMES
from qimen_lab.research.execution import execute

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="+", choices=NAMES)
    for name in parser.parse_args().names:
        execute(name)
