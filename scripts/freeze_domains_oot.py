"""只產生第 4.5 階段新增來源的時外預鎖清單，無明文讀取。"""

from qimen_lab.expansion.custody import freeze

if __name__ == "__main__":
    print("開放區時外預鎖摘要", freeze())
