"""先以 python -m qimen_lab.expansion.fetch 逐批下載，再執行本程式切分。"""

from qimen_lab.expansion.partition import active, split

if __name__ == "__main__":
    for k, counts in split().items():
        print(k, *counts)
    print("具備時間窗與雙類別的任務", len(active()))
