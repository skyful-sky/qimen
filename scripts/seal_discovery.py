"""封閉第一階段原始來源，不解除任何既有保留資料的隔離。"""

from argparse import ArgumentParser

from qimen_lab.data.custody import close_sources, check_sources


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    print("開放區清單", check_sources() if args.verify else close_sources())
